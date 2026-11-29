"""An in-memory repository for the rites tests: the ``RepoApi`` the GitHub client implements."""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

FIXTURES = Path(__file__).parent / "fixtures" / "haunted-house"


def git_sha(text: str) -> str:
    data = text.encode()
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()  # noqa: S324 (git object id)


def haunted_house() -> dict[str, str]:
    return {
        str(p.relative_to(FIXTURES)): p.read_text()
        for p in sorted(FIXTURES.rglob("*"))
        if p.is_file()
    }


class FakeRepo:
    def __init__(self, files: dict[str, str], default: str = "main") -> None:
        self.default = default
        self.blobs: dict[str, str] = {}
        self.trees: dict[str, dict[str, str]] = {}
        self.commits: dict[str, tuple[str, str | None]] = {}
        self.refs: dict[str, str] = {}
        self.prs: list[dict[str, Any]] = []
        self.calls: list[str] = []
        self.rate_remaining: int | None = 4000
        tree = self._store_tree({p: self._blob(t) for p, t in files.items()})
        commit = hashlib.sha1(f"commit0{tree}".encode()).hexdigest()  # noqa: S324
        self.commits[commit] = (tree, None)
        self.refs[default] = commit

    def _blob(self, text: str) -> str:
        sha = git_sha(text)
        self.blobs[sha] = text
        return sha

    def _store_tree(self, entries: dict[str, str]) -> str:
        sha = hashlib.sha1(repr(sorted(entries.items())).encode()).hexdigest()  # noqa: S324
        self.trees[sha] = dict(entries)
        return sha

    def push_to_default(self, path: str, text: str) -> None:
        """Another commit lands on the default branch after the plan was made."""
        head = self.refs[self.default]
        entries = {**self.trees[self.commits[head][0]], path: self._blob(text)}
        tree = self._store_tree(entries)
        commit = hashlib.sha1(f"push{tree}".encode()).hexdigest()  # noqa: S324
        self.commits[commit] = (tree, head)
        self.refs[self.default] = commit

    # RepoApi
    def default_branch(self) -> str:
        self.calls.append("default_branch")
        return self.default

    def head(self, branch: str) -> tuple[str, str]:
        self.calls.append("head")
        commit = self.refs[branch]
        return commit, self.commits[commit][0]

    def commit_tree(self, commit_sha: str) -> str:
        return self.commits[commit_sha][0]

    def tree(self, tree_sha: str) -> list[dict[str, Any]]:
        self.calls.append("tree")
        return [
            {"path": p, "mode": "100644", "type": "blob", "sha": s, "size": len(self.blobs[s])}
            for p, s in sorted(self.trees[tree_sha].items())
        ]

    def blob(self, sha: str) -> bytes:
        self.calls.append("blob")
        return self.blobs[sha].encode()

    def create_blob(self, text: str) -> str:
        self.calls.append("create_blob")
        return self._blob(text)

    def create_tree(self, base_tree: str, entries: list[dict[str, str]]) -> str:
        self.calls.append("create_tree")
        merged = {**self.trees[base_tree], **{e["path"]: e["sha"] for e in entries}}
        return self._store_tree(merged)

    def create_commit(self, message: str, tree: str, parent: str) -> str:
        self.calls.append("create_commit")
        sha = hashlib.sha1(f"{message}{tree}{parent}".encode()).hexdigest()  # noqa: S324
        self.commits[sha] = (tree, parent)
        return sha

    def get_ref(self, branch: str) -> str | None:
        return self.refs.get(branch)

    def create_ref(self, branch: str, sha: str) -> bool:
        self.calls.append("create_ref")
        assert branch.startswith("graveyard/"), "never a write outside graveyard/ branches"
        if branch in self.refs:
            return False
        self.refs[branch] = sha
        return True

    def find_open_pr(self, branch: str) -> dict[str, Any] | None:
        return next((p for p in self.prs if p["head"] == branch), None)

    def create_pr(self, title: str, head: str, base: str, body: str) -> dict[str, Any]:
        self.calls.append("create_pr")
        pr = {
            "number": len(self.prs) + 1,
            "html_url": f"https://github.com/olajaido/haunted-house/pull/{len(self.prs) + 1}",
            "head": head,
            "base": base,
            "title": title,
            "body": body,
            "draft": True,
        }
        self.prs.append(pr)
        return pr
