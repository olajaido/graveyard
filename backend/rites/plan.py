"""Make the plan of one rite (design 6.1). Reads the repository through ``RepoApi``; writes
nothing anywhere.

MVP scope: reincarnate for a dead direct dependency whose curated replacement is a built-in or
none (class native or removal),
npm (``package.json`` and ``package-lock.json`` v2 or v3) and PyPI (``requirements.txt``). No
package manager runs; no language model
is involved (D-WR-1, D-WR-2).
"""

from __future__ import annotations

import base64
import hashlib
import json
import posixpath
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Final

from core.purl import parse_purl, registry_name
from exhume.validate import parse_repo
from rites import callsites, diffing, lock_npm, manifest_npm, manifest_py
from rites.catalog import Alternative, find
from rites.errors import RiteError
from rites.github import RepoApi

MAX_FILES: Final = 10
MAX_MANIFEST_BYTES: Final = 2_000_000
RITE_ID: Final = re.compile(r"[a-z2-7]{26}")
TYPE: Final = "reincarnate"


@dataclass(frozen=True)
class FileEdit:
    path: str
    mode: str
    base_sha: str
    old_text: str
    new_text: str


@dataclass(frozen=True)
class Plan:
    rite_id: str
    repo: str
    default_branch: str
    base_commit: str
    base_tree: str
    package: str
    ecosystem: str
    alternative: Alternative
    edits: tuple[FileEdit, ...]
    lockfile_mode: str  # edited | instructions | none
    lockfile_note: str
    searched: int  # source files searched for call sites
    model_version: str = "v2"
    warnings: tuple[str, ...] = field(default=())
    digest: str = ""


def rite_id_for(scan_id: str, purl: str, rite_type: str = TYPE) -> str:
    """Deterministic, unguessable without the scan id (D-WR-6): 26 base32 characters of a
    SHA-256.
    """
    h = hashlib.sha256(f"{scan_id}|{purl}|{rite_type}".encode()).digest()
    return base64.b32encode(h[:16]).decode().rstrip("=").lower()


def digest_of(base_commit: str, package: str, edits: Sequence[FileEdit], lockfile_mode: str) -> str:
    """What the user approves: the base commit and, per file, the base blob and the new hash."""
    doc = {
        "base": base_commit,
        "package": package,
        "lockfile": lockfile_mode,
        "files": [
            {
                "path": e.path,
                "base": e.base_sha,
                "new": hashlib.sha256(e.new_text.encode()).hexdigest(),
            }
            for e in edits
        ],
    }
    return hashlib.sha256(
        json.dumps(doc, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def _text(api: RepoApi, sha: str) -> str:
    try:
        return api.blob(sha).decode("utf-8")
    except UnicodeDecodeError:
        raise RiteError("UNSUPPORTED_FORMAT") from None


def _manifests_for(node: Mapping[str, Any], scan: Mapping[str, Any], ecosystem: str) -> list[str]:
    """Lockfile paths (as the scan stored them) of the services that hold this package, for its
    ecosystem.
    """
    wanted = set(node.get("services") or [])
    out: list[str] = []
    for service in scan.get("services") or []:
        if not isinstance(service, Mapping) or service.get("id") not in wanted:
            continue
        for manifest in service.get("manifests") or []:
            if (
                isinstance(manifest, Mapping)
                and manifest.get("ecosystem") == ecosystem
                and isinstance(manifest.get("path"), str)
            ):
                out.append(manifest["path"])
    return sorted(set(out))


def _model_version(node: Mapping[str, Any]) -> str:
    value = node.get("modelVersion")
    return (
        value if isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9._-]{1,16}", value) else "v2"
    )


def make_plan(
    api: RepoApi, *, scan_id: str, scan: Mapping[str, Any], node: Mapping[str, Any]
) -> Plan:
    purl = parse_purl(str(node["purl"]))
    ecosystem, package = str(purl.ecosystem), registry_name(purl)
    alternative = find(ecosystem, package)
    if alternative is None:
        raise RiteError("NO_ALTERNATIVE")
    if not node.get("direct"):
        raise RiteError("NOT_DIRECT")
    source = scan.get("source") or {}
    repo_name = source.get("repo") if isinstance(source, Mapping) else None
    if not isinstance(repo_name, str):
        raise RiteError("INVALID_INPUT")
    default = api.default_branch()
    ref = source.get("ref")
    if isinstance(ref, str) and ref != default:
        raise RiteError("REF_NOT_DEFAULT")
    commit, tree_sha = api.head(default)
    entries = api.tree(tree_sha)
    by_path = {str(e["path"]): e for e in entries if e.get("type") == "blob"}

    # The files to edit.
    targets: list[tuple[str, str]] = []  # (manifest path, lockfile path or "")
    for lock_path in _manifests_for(node, scan, ecosystem):
        name = posixpath.basename(lock_path)
        folder = posixpath.dirname(lock_path)
        if ecosystem == "npm":
            manifest = posixpath.join(folder, "package.json")
            if manifest not in by_path or lock_path not in by_path:
                raise RiteError("UNSUPPORTED_FORMAT")
            targets.append((manifest, lock_path))
        elif name == "requirements.txt":
            if lock_path not in by_path:
                raise RiteError("UNSUPPORTED_FORMAT")
            targets.append((lock_path, ""))
        else:  # poetry.lock, uv.lock: deferred
            raise RiteError("UNSUPPORTED_FORMAT")
    if not targets or len(targets) > MAX_FILES:
        raise RiteError("NOT_DIRECT" if not targets else "RITE_TOO_LARGE")

    # Call sites: refuse while anything still imports the package (code rewrites are deferred).
    source_paths = callsites.source_paths(entries, ecosystem)
    if len(source_paths) > callsites.MAX_FILES:
        raise RiteError("RITE_TOO_LARGE")
    sources = {p: _text(api, str(by_path[p]["sha"])) for p in source_paths}
    if callsites.find_uses(ecosystem, alternative.import_names, sources):
        raise RiteError("CALL_SITES_FOUND")

    edits: list[FileEdit] = []
    lockfile_mode, note = "none", ""
    for manifest, lock_path in targets:
        entry = by_path[manifest]
        if isinstance(entry.get("size"), int) and entry["size"] > MAX_MANIFEST_BYTES:
            raise RiteError("RITE_TOO_LARGE")
        old = _text(api, str(entry["sha"]))
        if ecosystem == "npm":
            new, _groups = manifest_npm.remove_dependency(old, package)
        else:
            new = manifest_py.remove_requirement(old, package)
        edits.append(FileEdit(manifest, str(entry["mode"]), str(entry["sha"]), old, new))
        if lock_path:
            lock_entry = by_path[lock_path]
            if isinstance(lock_entry.get("size"), int) and lock_entry["size"] > MAX_MANIFEST_BYTES:
                raise RiteError("RITE_TOO_LARGE")
            lock_old = _text(api, str(lock_entry["sha"]))
            lock_new = lock_npm.remove_leaf(lock_old, package)
            if lock_new is None:
                lockfile_mode = "instructions"
                note = (
                    f"The lockfile {lock_path} was not changed. "
                    f"Run `{lock_npm.INSTRUCTION}` and commit the result."
                )
            else:
                if lockfile_mode != "instructions":
                    lockfile_mode = "edited"
                    note = (
                        "The package entry was removed from the lockfile "
                        "(it had no dependencies of its own and nothing depends on it)."
                    )
                edits.append(
                    FileEdit(
                        lock_path,
                        str(lock_entry["mode"]),
                        str(lock_entry["sha"]),
                        lock_old,
                        lock_new,
                    )
                )
    warnings: list[str] = []
    if ecosystem == "pypi":
        warnings.append(
            "A transitive requirement of another package may still install it; "
            "check your lock or constraints files."
        )
    done = tuple(edits)
    return Plan(
        rite_id=rite_id_for(scan_id, str(node["purl"])),
        repo=parse_repo(repo_name).full_name,
        default_branch=default,
        base_commit=commit,
        base_tree=tree_sha,
        package=package,
        ecosystem=ecosystem,
        alternative=alternative,
        edits=done,
        lockfile_mode=lockfile_mode,
        lockfile_note=note,
        searched=len(sources),
        model_version=_model_version(node),
        warnings=tuple(warnings),
        digest=digest_of(commit, package, done, lockfile_mode),
    )


def files_view(plan: Plan) -> list[dict[str, Any]]:
    out = []
    for e in plan.edits:
        diff, add, delete = diffing.unified(e.path, e.old_text, e.new_text)
        out.append(
            {
                "path": e.path,
                "status": "modified",
                "additions": add,
                "deletions": delete,
                "diff": diff,
            }
        )
    return out
