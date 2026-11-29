"""The GitHub client against recorded-shape answers (httpx MockTransport). No network."""

from __future__ import annotations

import base64
import json
from collections.abc import Callable
from typing import Any

import httpx
import jwt
import pytest

from core.sources.secret import SecretToken
from exhume.tests.support import make_key as keypair
from exhume.validate import Repo
from rites.errors import RiteError
from rites.github import GithubRepoApi, installation_id, scoped_token

REPO = Repo("olajaido", "haunted-house")
NOW = 1_763_000_000
SHA = "a" * 40


def client(handler: Callable[[httpx.Request], httpx.Response]) -> httpx.Client:
    return httpx.Client(base_url="https://api.github.com", transport=httpx.MockTransport(handler))


def api(handler: Callable[[httpx.Request], httpx.Response]) -> GithubRepoApi:
    return GithubRepoApi(client(handler), SecretToken("ghs_" + "x" * 30), REPO)


def code_of(call: Callable[[], Any]) -> str:
    with pytest.raises(RiteError) as info:
        call()
    return info.value.code


# ----------------------------------------------------------------------- the app
def test_the_installation_is_looked_up_for_this_repository_with_an_app_jwt() -> None:
    private, public = keypair()
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={"id": 4242})

    assert installation_id(client(handler), "123", private, REPO, NOW) == "4242"
    [request] = seen
    assert request.url.path == "/repos/olajaido/haunted-house/installation"
    token = request.headers["authorization"].removeprefix("Bearer ")
    assert (
        jwt.decode(token, public, algorithms=["RS256"], options={"verify_exp": False})["iss"]
        == "123"
    )


@pytest.mark.parametrize(
    ("status", "code"), [(404, "APP_NOT_INSTALLED"), (401, "GITHUB_FAILED"), (500, "GITHUB_FAILED")]
)
def test_a_missing_installation_is_a_fixed_code(status: int, code: str) -> None:
    private, _ = keypair()
    assert (
        code_of(
            lambda: installation_id(
                client(lambda r: httpx.Response(status, json={"message": "secret"})),
                "1",
                private,
                REPO,
                NOW,
            )
        )
        == code
    )


def test_the_installation_token_is_scoped_to_one_repository_and_two_permissions() -> None:
    private, _ = keypair()
    bodies: list[Any] = []

    def handler(request: httpx.Request) -> httpx.Response:
        bodies.append(json.loads(request.content))
        assert request.url.path == "/app/installations/4242/access_tokens"
        return httpx.Response(201, json={"token": "ghs_" + "t" * 30})

    token = scoped_token(client(handler), "123", "4242", private, REPO, NOW)
    assert bodies == [
        {
            "repositories": ["haunted-house"],
            "permissions": {"contents": "write", "pull_requests": "write"},
        }
    ]
    assert "ghs_" not in repr(token) and "ghs_" not in str(token)


def test_a_failed_token_request_never_shows_what_github_said() -> None:
    private, _ = keypair()
    assert (
        code_of(
            lambda: scoped_token(
                client(lambda r: httpx.Response(403, json={"message": "ghs_leak"})),
                "1",
                "4242",
                private,
                REPO,
                NOW,
            )
        )
        == "GITHUB_FAILED"
    )
    assert (
        code_of(
            lambda: scoped_token(
                client(lambda r: httpx.Response(404)), "1", "4242", private, REPO, NOW
            )
        )
        == "APP_NOT_INSTALLED"
    )
    assert (
        code_of(
            lambda: scoped_token(
                client(lambda r: httpx.Response(201, json={})), "1", "4242", private, REPO, NOW
            )
        )
        == "GITHUB_FAILED"
    )


# --------------------------------------------------------------------- the repository
def test_reads_use_the_installation_token_and_fixed_paths() -> None:
    seen: list[tuple[str, str, str]] = []
    entries = [{"path": "package.json", "type": "blob", "sha": SHA, "mode": "100644", "size": 3}]

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(
            (
                request.method,
                request.url.path + ("?" + request.url.query.decode() if request.url.query else ""),
                request.headers["authorization"],
            )
        )
        path = request.url.path
        if path.endswith("/git/ref/heads/main"):
            return httpx.Response(200, json={"object": {"sha": SHA}})
        if path.endswith(f"/git/commits/{SHA}"):
            return httpx.Response(200, json={"tree": {"sha": "b" * 40}})
        if "/git/trees/" in path:
            return httpx.Response(200, json={"tree": entries, "truncated": False})
        if "/git/blobs/" in path:
            return httpx.Response(
                200, json={"encoding": "base64", "content": base64.b64encode(b"hi").decode()}
            )
        return httpx.Response(
            200,
            json={"default_branch": "main"},
            headers={"x-ratelimit-remaining": "4999", "x-ratelimit-limit": "5000"},
        )

    repo = api(handler)
    assert repo.default_branch() == "main"
    assert repo.head("main") == (SHA, "b" * 40)
    assert repo.tree("b" * 40) == entries
    assert repo.blob(SHA) == b"hi"
    assert (repo.rate_remaining, repo.rate_limit) == (4999, 5000)
    assert {s[2] for s in seen} == {"Bearer ghs_" + "x" * 30}
    assert all(s[1].startswith("/repos/olajaido/haunted-house") for s in seen)
    assert "/repos/olajaido/haunted-house/git/trees/" + "b" * 40 + "?recursive=1" in [
        s[1] for s in seen
    ]


def test_a_truncated_tree_is_too_large_and_a_bad_answer_is_a_fixed_code() -> None:
    assert (
        code_of(
            lambda: api(lambda r: httpx.Response(200, json={"tree": [], "truncated": True})).tree(
                "b" * 40
            )
        )
        == "RITE_TOO_LARGE"
    )
    assert (
        code_of(lambda: api(lambda r: httpx.Response(500, text="ghs_boom")).default_branch())
        == "GITHUB_FAILED"
    )
    assert (
        code_of(
            lambda: api(
                lambda r: httpx.Response(200, json={"encoding": "utf-8", "content": "x"})
            ).blob(SHA)
        )
        == "GITHUB_FAILED"
    )
    assert code_of(lambda: api(lambda r: httpx.Response(404)).head("main")) == "GITHUB_FAILED"

    def boom(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("ghs_secret in the message")

    assert code_of(lambda: api(boom).default_branch()) == "GITHUB_FAILED"


def test_the_writes_are_blob_tree_commit_ref_and_one_draft_pr() -> None:
    sent: list[tuple[str, str, Any]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content) if request.content else None
        sent.append(
            (request.method, request.url.path.removeprefix("/repos/olajaido/haunted-house"), body)
        )
        path = request.url.path
        if path.endswith("/git/blobs"):
            return httpx.Response(201, json={"sha": "1" * 40})
        if path.endswith("/git/trees"):
            return httpx.Response(201, json={"sha": "2" * 40})
        if path.endswith("/git/commits"):
            return httpx.Response(201, json={"sha": "3" * 40})
        if path.endswith("/git/refs"):
            return httpx.Response(201, json={})
        return httpx.Response(
            201, json={"html_url": "https://github.com/olajaido/haunted-house/pull/9", "number": 9}
        )

    repo = api(handler)
    assert repo.create_blob("text") == "1" * 40
    assert (
        repo.create_tree(
            "b" * 40, [{"path": "a", "mode": "100644", "type": "blob", "sha": "1" * 40}]
        )
        == "2" * 40
    )
    assert repo.create_commit("msg", "2" * 40, SHA) == "3" * 40
    assert repo.create_ref("graveyard/reincarnate/querystring-abcdefgh", "3" * 40) is True
    pr = repo.create_pr("title", "graveyard/reincarnate/querystring-abcdefgh", "main", "body")
    assert pr["number"] == 9
    assert [(m, p) for m, p, _ in sent] == [
        ("POST", "/git/blobs"),
        ("POST", "/git/trees"),
        ("POST", "/git/commits"),
        ("POST", "/git/refs"),
        ("POST", "/pulls"),
    ]
    assert sent[3][2] == {
        "ref": "refs/heads/graveyard/reincarnate/querystring-abcdefgh",
        "sha": "3" * 40,
    }
    assert sent[1][2]["base_tree"] == "b" * 40 and sent[2][2]["parents"] == [SHA]
    # A draft, not editable by maintainers, aimed at the default branch.
    assert sent[4][2] == {
        "title": "title",
        "head": "graveyard/reincarnate/querystring-abcdefgh",
        "base": "main",
        "body": "body",
        "draft": True,
        "maintainer_can_modify": False,
    }


@pytest.mark.parametrize(
    "branch",
    [
        "main",
        "master",
        "graveyard/",
        "graveyard/x/../y",
        "refs/heads/main",
        "graveyard/UPPER/x",
        "x/graveyard/a/b",
    ],
)
def test_a_ref_outside_the_graveyard_branches_is_never_created(branch: str) -> None:
    calls: list[str] = []
    repo = api(lambda r: calls.append(r.url.path) or httpx.Response(201, json={}))  # type: ignore[func-returns-value]
    assert code_of(lambda: repo.create_ref(branch, "3" * 40)) == "INTERNAL"
    assert calls == []


def test_an_existing_ref_is_reported_not_overwritten() -> None:
    repo = api(lambda r: httpx.Response(422, json={"message": "Reference already exists"}))
    assert repo.create_ref("graveyard/reincarnate/x-abcdefgh", "3" * 40) is False
    assert (
        code_of(
            lambda: api(lambda r: httpx.Response(500)).create_ref(
                "graveyard/reincarnate/x-abcdefgh", "3" * 40
            )
        )
        == "GITHUB_FAILED"
    )


def test_the_open_pull_request_is_found_by_its_head_branch() -> None:
    seen: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(str(request.url))
        return httpx.Response(
            200,
            json=[{"number": 3, "html_url": "https://github.com/olajaido/haunted-house/pull/3"}],
        )

    found = api(handler).find_open_pr("graveyard/reincarnate/x-abcdefgh")
    assert found is not None and found["number"] == 3
    assert "head=olajaido:graveyard/reincarnate/x-abcdefgh" in seen[0] and "state=open" in seen[0]
    assert api(lambda r: httpx.Response(200, json=[])).find_open_pr("graveyard/a/b") is None


def test_get_ref_and_commit_tree() -> None:
    assert api(lambda r: httpx.Response(404)).get_ref("graveyard/a/b") is None
    assert api(lambda r: httpx.Response(200, json={"object": {"sha": SHA}})).get_ref("main") == SHA
    assert (
        code_of(
            lambda: api(lambda r: httpx.Response(200, json={"object": {"sha": "nope"}})).get_ref(
                "main"
            )
        )
        == "GITHUB_FAILED"
    )
    assert (
        api(lambda r: httpx.Response(200, json={"tree": {"sha": "c" * 40}})).commit_tree(SHA)
        == "c" * 40
    )
    assert (
        code_of(lambda: api(lambda r: httpx.Response(200, json={})).commit_tree(SHA))
        == "GITHUB_FAILED"
    )
    assert (
        code_of(
            lambda: api(lambda r: httpx.Response(200, json={"html_url": 1})).create_pr(
                "t", "h", "main", "b"
            )
        )
        == "GITHUB_FAILED"
    )
