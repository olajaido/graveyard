"""The GitHub calls of a rite (design 6, 7). The httpx client (base_url https://api.github.com)
and the token are passed in.

Every URL is built here from a validated ``Repo`` and fixed segments; nothing taken from a
response is followed as a URL. The token is
wrapped in ``SecretToken`` and revealed only to build the Authorization header. This module only
reads, and writes a new
branch, its commit and one draft pull request; it has no merge, no ready-for-review and no
default-branch write.
"""

from __future__ import annotations

import base64
import re
from typing import Any, Final, Protocol

import httpx

from core.sources.secret import SecretToken
from exhume.github_app import make_jwt
from exhume.validate import Repo
from rites.errors import RiteError

HEADERS: Final = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}
BRANCH: Final = re.compile(r"graveyard/[a-z0-9-]{1,30}/[a-z0-9-]{1,60}")
SHA: Final = re.compile(r"[0-9a-f]{40}")
MAX_TREE: Final = 20000


class RepoApi(Protocol):
    """What a plan and a pull request need from a repository. The fake of the tests implements the
    same.
    """

    def default_branch(self) -> str: ...
    def head(self, branch: str) -> tuple[str, str]: ...  # (commit sha, tree sha)
    def tree(self, tree_sha: str) -> list[dict[str, Any]]: ...
    def blob(self, sha: str) -> bytes: ...
    def create_blob(self, text: str) -> str: ...
    def create_tree(self, base_tree: str, entries: list[dict[str, str]]) -> str: ...
    def create_commit(self, message: str, tree: str, parent: str) -> str: ...
    def get_ref(self, branch: str) -> str | None: ...
    def create_ref(self, branch: str, sha: str) -> bool: ...
    def commit_tree(self, commit_sha: str) -> str: ...
    def find_open_pr(self, branch: str) -> dict[str, Any] | None: ...
    def create_pr(self, title: str, head: str, base: str, body: str) -> dict[str, Any]: ...


def installation_id(client: httpx.Client, app_id: str, pem: str, repo: Repo, now: int) -> str:
    """The id of the Rites app's installation on ``repo``. ``APP_NOT_INSTALLED`` when there
    is none.
    """
    jwt = make_jwt(app_id, pem, now)
    try:
        response = client.get(
            f"/repos/{repo.owner}/{repo.name}/installation",
            headers={**HEADERS, "Authorization": f"Bearer {jwt}"},
        )
    except httpx.HTTPError:
        raise RiteError("GITHUB_FAILED") from None
    if response.status_code == 404:
        raise RiteError("APP_NOT_INSTALLED")
    if response.status_code != 200:
        raise RiteError("GITHUB_FAILED")
    value = response.json().get("id")
    if not isinstance(value, int) or isinstance(value, bool):
        raise RiteError("GITHUB_FAILED")
    return str(value)


def scoped_token(
    client: httpx.Client, app_id: str, installation: str, pem: str, repo: Repo, now: int
) -> SecretToken:
    """A token for this one repository with contents and pull requests write, and nothing else (WR-
    PR-3).
    """
    jwt = make_jwt(app_id, pem, now)
    body = {
        "repositories": [repo.name],
        "permissions": {"contents": "write", "pull_requests": "write"},
    }
    try:
        response = client.post(
            f"/app/installations/{installation}/access_tokens",
            json=body,
            headers={**HEADERS, "Authorization": f"Bearer {jwt}"},
        )
    except httpx.HTTPError:
        raise RiteError("GITHUB_FAILED") from None
    if response.status_code == 404:
        raise RiteError("APP_NOT_INSTALLED")
    if response.status_code != 201:
        raise RiteError("GITHUB_FAILED")
    try:
        return SecretToken(str(response.json()["token"]))
    except (ValueError, KeyError, TypeError):
        raise RiteError("GITHUB_FAILED") from None


class GithubRepoApi:
    def __init__(self, client: httpx.Client, token: SecretToken, repo: Repo) -> None:
        self._client = client
        self._token = token
        self._base = f"/repos/{repo.owner}/{repo.name}"
        self._owner = repo.owner
        self.rate_remaining: int | None = None
        self.rate_limit: int | None = None

    def _call(
        self, method: str, path: str, *, json: Any = None, ok: tuple[int, ...] = (200,)
    ) -> httpx.Response:
        try:
            response = self._client.request(
                method,
                self._base + path,
                json=json,
                headers={**HEADERS, "Authorization": f"Bearer {self._token.reveal()}"},
            )
        except httpx.HTTPError:
            raise RiteError("GITHUB_FAILED") from None
        for name, attr in (
            ("x-ratelimit-remaining", "rate_remaining"),
            ("x-ratelimit-limit", "rate_limit"),
        ):
            value = response.headers.get(name)
            if value is not None and value.isdigit():
                setattr(self, attr, int(value))
        if response.status_code not in ok:
            raise RiteError("GITHUB_FAILED")
        return response

    def default_branch(self) -> str:
        name = self._call("GET", "").json().get("default_branch")
        if not isinstance(name, str) or not name:
            raise RiteError("GITHUB_FAILED")
        return name

    def get_ref(self, branch: str) -> str | None:
        try:
            response = self._client.get(
                f"{self._base}/git/ref/heads/{branch}",
                headers={**HEADERS, "Authorization": f"Bearer {self._token.reveal()}"},
            )
        except httpx.HTTPError:
            raise RiteError("GITHUB_FAILED") from None
        if response.status_code == 404:
            return None
        if response.status_code != 200:
            raise RiteError("GITHUB_FAILED")
        sha = response.json().get("object", {}).get("sha")
        if not isinstance(sha, str) or not SHA.fullmatch(sha):
            raise RiteError("GITHUB_FAILED")
        return sha

    def commit_tree(self, commit_sha: str) -> str:
        tree = self._call("GET", f"/git/commits/{commit_sha}").json().get("tree", {}).get("sha")
        if not isinstance(tree, str) or not SHA.fullmatch(tree):
            raise RiteError("GITHUB_FAILED")
        return tree

    def head(self, branch: str) -> tuple[str, str]:
        commit = self.get_ref(branch)
        if commit is None:
            raise RiteError("GITHUB_FAILED")
        return commit, self.commit_tree(commit)

    def tree(self, tree_sha: str) -> list[dict[str, Any]]:
        data = self._call("GET", f"/git/trees/{tree_sha}?recursive=1").json()
        entries = data.get("tree")
        if data.get("truncated") or not isinstance(entries, list) or len(entries) > MAX_TREE:
            raise RiteError("RITE_TOO_LARGE")
        return [e for e in entries if isinstance(e, dict)]

    def blob(self, sha: str) -> bytes:
        data = self._call("GET", f"/git/blobs/{sha}").json()
        if data.get("encoding") != "base64" or not isinstance(data.get("content"), str):
            raise RiteError("GITHUB_FAILED")
        return base64.b64decode(data["content"])

    def create_blob(self, text: str) -> str:
        return str(
            self._call(
                "POST", "/git/blobs", json={"content": text, "encoding": "utf-8"}, ok=(201,)
            ).json()["sha"]
        )

    def create_tree(self, base_tree: str, entries: list[dict[str, str]]) -> str:
        return str(
            self._call(
                "POST", "/git/trees", json={"base_tree": base_tree, "tree": entries}, ok=(201,)
            ).json()["sha"]
        )

    def create_commit(self, message: str, tree: str, parent: str) -> str:
        body = {"message": message, "tree": tree, "parents": [parent]}
        return str(self._call("POST", "/git/commits", json=body, ok=(201,)).json()["sha"])

    def create_ref(self, branch: str, sha: str) -> bool:
        """Create ``refs/heads/<branch>`` (a ``graveyard/...`` branch only). False when it already
        exists.
        """
        if BRANCH.fullmatch(branch) is None:
            raise RiteError("INTERNAL")
        try:
            response = self._client.post(
                f"{self._base}/git/refs",
                json={"ref": f"refs/heads/{branch}", "sha": sha},
                headers={**HEADERS, "Authorization": f"Bearer {self._token.reveal()}"},
            )
        except httpx.HTTPError:
            raise RiteError("GITHUB_FAILED") from None
        if response.status_code == 422:
            return False
        if response.status_code != 201:
            raise RiteError("GITHUB_FAILED")
        return True

    def find_open_pr(self, branch: str) -> dict[str, Any] | None:
        data = self._call("GET", f"/pulls?state=open&head={self._owner}:{branch}").json()
        if isinstance(data, list) and data and isinstance(data[0], dict):
            return data[0]
        return None

    def create_pr(self, title: str, head: str, base: str, body: str) -> dict[str, Any]:
        payload = {
            "title": title,
            "head": head,
            "base": base,
            "body": body,
            "draft": True,
            "maintainer_can_modify": False,
        }
        data = self._call("POST", "/pulls", json=payload, ok=(201,)).json()
        if (
            not isinstance(data, dict)
            or not isinstance(data.get("html_url"), str)
            or not isinstance(data.get("number"), int)
        ):
            raise RiteError("GITHUB_FAILED")
        return data
