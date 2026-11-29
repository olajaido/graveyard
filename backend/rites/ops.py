"""The two operations of the rites function: ``plan`` and ``open_pr`` (design 6.1, 7.1). All
checks come before any write.

Everything with a side effect is in ``RitesDeps``; ``workflow/runtime.py`` builds the real one and
the tests pass fakes.
"""

from __future__ import annotations

import json
import logging
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Final

from core.scan.ids import is_scan_id
from exhume.validate import Repo, parse_repo
from rites import body
from rites.catalog import Alternative
from rites.errors import RiteError
from rites.github import RepoApi
from rites.plan import RITE_ID, TYPE, FileEdit, Plan, digest_of, files_view, make_plan
from scan.rites_store import RiteTable
from scan.store import Artefacts, ScanTable

log = logging.getLogger("graveyard")
DIGEST: Final = re.compile(r"[0-9a-f]{64}")
DEFAULT_ALLOWED: Final = "olajaido/haunted-house"


@dataclass
class RitesDeps:
    scans: ScanTable
    rites: RiteTable
    artefacts: Artefacts
    param: Callable[[str], str]  # one SSM parameter below /graveyard/<env>/
    api_for: Callable[
        [Repo], RepoApi
    ]  # a repository client with a token scoped to that repo (raises APP_NOT_INSTALLED)
    now: Callable[[], float]
    metric: Callable[..., None]


def plan_key(rite_id: str) -> str:
    return f"rites/{rite_id}/plan.json"


def allowed_repos(param: Callable[[str], str]) -> set[str]:
    try:
        raw = param("rites/allowed-repos")
    except Exception:  # an unreadable list allows only the demo repository
        raw = DEFAULT_ALLOWED
    return {part.strip().lower() for part in raw.split(",") if part.strip()}


def _iso(epoch: float) -> str:
    return datetime.fromtimestamp(epoch, UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _window(epoch: float) -> str:
    return datetime.fromtimestamp(epoch, UTC).strftime("%Y%m%d%H")


# ------------------------------------------------------------------------------ serialise
def _to_json(plan: Plan) -> bytes:
    doc = {
        "riteId": plan.rite_id,
        "repo": plan.repo,
        "defaultBranch": plan.default_branch,
        "baseCommit": plan.base_commit,
        "baseTree": plan.base_tree,
        "package": plan.package,
        "ecosystem": plan.ecosystem,
        "alternative": {
            "ecosystem": plan.alternative.ecosystem,
            "name": plan.alternative.name,
            "kind": plan.alternative.kind,
            "replacement": plan.alternative.replacement,
            "importNames": list(plan.alternative.import_names),
            "note": plan.alternative.note,
        },
        "edits": [
            {
                "path": e.path,
                "mode": e.mode,
                "baseSha": e.base_sha,
                "old": e.old_text,
                "new": e.new_text,
            }
            for e in plan.edits
        ],
        "lockfileMode": plan.lockfile_mode,
        "lockfileNote": plan.lockfile_note,
        "searched": plan.searched,
        "modelVersion": plan.model_version,
        "warnings": list(plan.warnings),
        "digest": plan.digest,
    }
    return json.dumps(doc, separators=(",", ":")).encode()


def _from_json(raw: bytes) -> Plan:
    d = json.loads(raw)
    a = d["alternative"]
    return Plan(
        rite_id=d["riteId"],
        repo=d["repo"],
        default_branch=d["defaultBranch"],
        base_commit=d["baseCommit"],
        base_tree=d["baseTree"],
        package=d["package"],
        ecosystem=d["ecosystem"],
        alternative=Alternative(
            a["ecosystem"],
            a["name"],
            a["kind"],
            a["replacement"],
            tuple(a["importNames"]),
            a["note"],
        ),
        edits=tuple(
            FileEdit(e["path"], e["mode"], e["baseSha"], e["old"], e["new"]) for e in d["edits"]
        ),
        lockfile_mode=d["lockfileMode"],
        lockfile_note=d["lockfileNote"],
        searched=int(d["searched"]),
        model_version=d["modelVersion"],
        warnings=tuple(d["warnings"]),
        digest=d["digest"],
    )


def _pull_request(rite: Mapping[str, Any]) -> dict[str, Any] | None:
    if rite.get("status") != "PR_OPEN":
        return None
    return {
        "url": rite.get("prUrl"),
        "number": int(rite.get("prNumber", 0)),
        "branch": rite.get("branch"),
        "draft": True,
    }


# ---------------------------------------------------------------------------------- plan
def do_plan(deps: RitesDeps, *, scan_id: str, purl: str, rite_type: str) -> dict[str, Any]:
    if rite_type != TYPE or not is_scan_id(scan_id):
        raise RiteError("INVALID_INPUT")
    scan = deps.scans.get_scan(scan_id)
    node = deps.scans.get_node(scan_id, purl) if scan is not None else None
    if scan is None or node is None:
        raise RiteError("NOT_FOUND")
    source = scan.get("source")
    repo = parse_repo(source.get("repo") if isinstance(source, Mapping) else None)
    api = deps.api_for(repo)
    plan = make_plan(api, scan_id=scan_id, scan=scan, node=node)
    allowed = repo.full_name.lower() in allowed_repos(deps.param)
    deps.artefacts.put(plan_key(plan.rite_id), _to_json(plan))
    item = {
        "type": TYPE,
        "purl": str(node["purl"]),
        "status": "PLANNED",
        "repo": plan.repo,
        "digest": plan.digest,
        "planKey": plan_key(plan.rite_id),
        "createdAt": _iso(deps.now()),
    }
    deps.rites.put_rite(scan_id, plan.rite_id, item)  # no-op when its pull request is open already
    stored = deps.rites.get_rite(scan_id, plan.rite_id) or item
    deps.metric("RitesPlanned", 1)
    if api_remaining := getattr(api, "rate_remaining", None):
        deps.metric("GitHubRateLimitRemaining", api_remaining, app="rites")
    return {
        "riteId": plan.rite_id,
        "type": TYPE,
        "status": stored.get("status", "PLANNED"),
        "class": plan.alternative.kind,
        "effort": "S",
        "risk": "low",
        "package": plan.package,
        "repo": plan.repo,
        "defaultBranch": plan.default_branch,
        "alternative": {"replacement": plan.alternative.replacement, "note": plan.alternative.note},
        "files": files_view(plan),
        "lockfile": {"mode": plan.lockfile_mode, "note": plan.lockfile_note},
        "warnings": list(plan.warnings),
        "searchedFiles": plan.searched,
        "prEligible": allowed,
        "prBlockedReason": None if allowed else "REPO_NOT_ALLOWED",
        "planDigest": plan.digest,
        "pullRequest": _pull_request(stored),
    }


# ------------------------------------------------------------------------------ open_pr
def _refuse(deps: RitesDeps, code: str) -> RiteError:
    deps.metric("RitesPrRefused", 1, reason=code)
    return RiteError(code)


def do_open_pr(deps: RitesDeps, *, scan_id: str, rite_id: str, plan_digest: str) -> dict[str, Any]:
    if (
        not is_scan_id(scan_id)
        or RITE_ID.fullmatch(rite_id) is None
        or DIGEST.fullmatch(plan_digest) is None
    ):
        raise RiteError("INVALID_INPUT")
    rite = deps.rites.get_rite(scan_id, rite_id)
    if rite is None:
        raise RiteError("NOT_FOUND")
    if rite.get("status") == "PR_OPEN":  # idempotent: the same call returns the same pull request
        return {"riteId": rite_id, "status": "PR_OPEN", "pullRequest": _pull_request(rite)}
    if rite.get("digest") != plan_digest:
        raise _refuse(deps, "PLAN_CHANGED")
    repo = parse_repo(rite.get("repo"))
    if repo.full_name.lower() not in allowed_repos(deps.param):
        raise _refuse(deps, "REPO_NOT_ALLOWED")
    try:
        enabled = deps.param("rites/pr-enabled").strip().lower() != "false"
    except Exception:
        enabled = True
    if not enabled:
        raise _refuse(deps, "PR_DISABLED")
    plan = _from_json(deps.artefacts.get(str(rite["planKey"])))
    if (
        plan.digest != plan_digest
        or digest_of(plan.base_commit, plan.package, plan.edits, plan.lockfile_mode) != plan_digest
    ):
        raise _refuse(deps, "PLAN_CHANGED")
    now = deps.now()
    window = _window(now)
    seconds_left = 3600 - int(now) % 3600
    per_hour, per_repo = (
        int(deps.param("rites/pr-per-hour")),
        int(deps.param("rites/pr-per-repo-per-hour")),
    )
    if not deps.rites.hit("rites-pr", window, per_hour) or not deps.rites.hit(
        f"rites-pr#{repo.full_name.lower()}", window, per_repo
    ):
        deps.metric("RitesPrRefused", 1, reason="RATE_LIMITED")
        raise RiteError("RATE_LIMITED", retry_after=seconds_left)
    api = deps.api_for(repo)
    try:
        result = _write(deps, api, plan, scan_id, rite_id)
    except RiteError as exc:
        deps.rites.update_rite(
            scan_id, rite_id, status="PR_FAILED", error=exc.code, updatedAt=_iso(deps.now())
        )
        deps.metric("RitesPrRefused", 1, reason=exc.code)
        raise
    return result


def _write(deps: RitesDeps, api: RepoApi, plan: Plan, scan_id: str, rite_id: str) -> dict[str, Any]:
    head, head_tree = api.head(plan.default_branch)
    current = {
        str(e["path"]): str(e["sha"]) for e in api.tree(head_tree) if e.get("type") == "blob"
    }
    if any(current.get(e.path) != e.base_sha for e in plan.edits):
        raise RiteError("PLAN_STALE")
    branch = body.branch_name(plan)
    pr = api.find_open_pr(branch)
    if pr is None:
        entries = [
            {"path": e.path, "mode": e.mode, "type": "blob", "sha": api.create_blob(e.new_text)}
            for e in plan.edits
        ]
        tree = api.create_tree(head_tree, entries)
        commit = api.create_commit(body.commit_message(plan), tree, head)
        if not api.create_ref(branch, commit):
            existing = api.get_ref(branch)
            if existing is None or api.commit_tree(existing) != tree:
                raise RiteError("BRANCH_CONFLICT")
        node = deps.scans.get_node(scan_id, _purl_of(deps, scan_id, rite_id)) or {}
        pr = api.create_pr(body.title(plan), branch, plan.default_branch, body.pr_body(plan, node))
    number, url = int(pr["number"]), str(pr["html_url"])
    deps.rites.update_rite(
        scan_id,
        rite_id,
        status="PR_OPEN",
        prUrl=url,
        prNumber=number,
        branch=branch,
        updatedAt=_iso(deps.now()),
    )
    deps.metric("RitesPrOpened", 1)
    if remaining := getattr(api, "rate_remaining", None):
        deps.metric("GitHubRateLimitRemaining", remaining, app="rites")
    return {
        "riteId": rite_id,
        "status": "PR_OPEN",
        "pullRequest": {"url": url, "number": number, "branch": branch, "draft": True},
    }


def _purl_of(deps: RitesDeps, scan_id: str, rite_id: str) -> str:
    rite = deps.rites.get_rite(scan_id, rite_id) or {}
    return str(rite.get("purl", ""))
