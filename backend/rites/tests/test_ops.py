from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from rites import ops
from rites.errors import CODES, RiteError
from rites.tests.conftest import NPM_NODE, PY_NODE, Env

NPM = str(NPM_NODE["purl"])
PY = str(PY_NODE["purl"])


def plan(env: Env, purl: str = NPM) -> dict[str, Any]:
    return ops.do_plan(env.deps(), scan_id=env.scan_id, purl=purl, rite_type="reincarnate")


def open_pr(env: Env, rite: dict[str, Any]) -> dict[str, Any]:
    return ops.do_open_pr(
        env.deps(), scan_id=env.scan_id, rite_id=rite["riteId"], plan_digest=rite["planDigest"]
    )


def code_of(call) -> str:  # type: ignore[no-untyped-def]
    with pytest.raises(RiteError) as info:
        call()
    return info.value.code


# ------------------------------------------------------------------------------- plan
def test_the_npm_plan_removes_the_dependency_and_the_lockfile_entry(env: Env) -> None:
    out = plan(env)
    assert (
        out["status"] == "PLANNED" and out["class"] == "native" and out["package"] == "querystring"
    )
    assert [f["path"] for f in out["files"]] == ["package.json", "package-lock.json"]
    assert out["lockfile"]["mode"] == "edited"
    assert out["prEligible"] is True and out["prBlockedReason"] is None
    assert out["searchedFiles"] == 0
    diff = out["files"][0]["diff"]
    assert '-    "querystring": "0.2.1",' in diff and diff.startswith(
        "--- a/package.json\n+++ b/package.json\n"
    )
    assert out["files"][0]["additions"] == 0 and out["files"][0]["deletions"] == 1
    assert len(out["planDigest"]) == 64


def test_the_pypi_plan_removes_the_requirement_line(env: Env) -> None:
    out = plan(env, PY)
    assert [f["path"] for f in out["files"]] == ["services/worker/requirements.txt"]
    assert out["lockfile"]["mode"] == "none"
    assert out["files"][0]["deletions"] == 1 and "-argparse==1.4.0" in out["files"][0]["diff"]


def test_the_plan_writes_nothing_to_the_repository(env: Env) -> None:
    plan(env)
    assert not {c for c in env.repo.calls if c.startswith("create_")}


def test_planning_twice_gives_the_same_rite_and_digest(env: Env) -> None:
    first, second = plan(env), plan(env)
    assert first["riteId"] == second["riteId"] and first["planDigest"] == second["planDigest"]
    assert plan(env, PY)["riteId"] != first["riteId"]


def test_a_repository_off_the_allow_list_gets_a_plan_but_no_pull_request(env: Env) -> None:
    env.params["rites/allowed-repos"] = "someone/else"
    out = plan(env)
    assert out["prEligible"] is False and out["prBlockedReason"] == "REPO_NOT_ALLOWED"


def test_an_unreadable_allow_list_allows_only_the_demo_repository(env: Env) -> None:
    del env.params["rites/allowed-repos"]
    assert plan(env)["prEligible"] is True  # olajaido/haunted-house is the default


@pytest.mark.parametrize(
    ("setup", "purl", "code"),
    [
        (lambda e: setattr(e, "installed", False), NPM, "APP_NOT_INSTALLED"),
        (lambda e: None, "pkg:npm/axios@1.21.1", "NOT_FOUND"),
        (lambda e: None, "pkg:npm/%40scope/nothing@1.0.0", "NOT_FOUND"),
    ],
)
def test_plan_refusals(env: Env, setup, purl: str, code: str) -> None:  # type: ignore[no-untyped-def]
    setup(env)
    assert code_of(lambda: plan(env, purl)) == code


def test_a_package_without_a_curated_replacement_has_no_rite(env: Env) -> None:
    env.scans.put_nodes(env.scan_id, [{**NPM_NODE, "purl": "pkg:npm/axios@1.21.1"}])
    assert code_of(lambda: plan(env, "pkg:npm/axios@1.21.1")) == "NO_ALTERNATIVE"


def test_a_transitive_package_is_refused(env: Env) -> None:
    env.scans.put_nodes(env.scan_id, [{**NPM_NODE, "direct": False}])
    assert code_of(lambda: plan(env)) == "NOT_DIRECT"


def test_a_scan_of_another_ref_is_refused(env: Env) -> None:
    env.scans.scans[env.scan_id]["source"]["ref"] = "v1.0.0"
    assert code_of(lambda: plan(env)) == "REF_NOT_DEFAULT"
    env.scans.scans[env.scan_id]["source"]["ref"] = "main"
    assert plan(env)["status"] == "PLANNED"


def test_a_repository_that_still_imports_the_package_gets_no_change(env: Env) -> None:
    env.repo.push_to_default("src/index.js", "const qs = require('querystring');\n")
    assert code_of(lambda: plan(env)) == "CALL_SITES_FOUND"
    assert plan(env, PY)["status"] == "PLANNED"  # a JavaScript import does not block a Python rite


def test_source_files_without_an_import_are_searched_and_counted(env: Env) -> None:
    env.repo.push_to_default("src/index.js", "console.log('hi');\n")
    assert plan(env)["searchedFiles"] == 1


def test_too_many_source_files_fail_closed(env: Env) -> None:
    for i in range(41):
        env.repo.push_to_default(f"src/f{i}.js", "export {};\n")
    assert code_of(lambda: plan(env)) == "RITE_TOO_LARGE"


def test_a_poetry_service_is_not_supported_yet(env: Env) -> None:
    env.scans.scans[env.scan_id]["services"][1]["manifests"] = [
        {"ecosystem": "pypi", "path": "services/worker/poetry.lock"}
    ]
    assert code_of(lambda: plan(env, PY)) == "UNSUPPORTED_FORMAT"


def test_a_package_json_that_would_be_reformatted_is_refused(env: Env) -> None:
    env.repo.push_to_default("package.json", '{"dependencies": {"querystring": "0.2.1"}}')
    assert code_of(lambda: plan(env)) == "UNSUPPORTED_FORMAT"


# --------------------------------------------------------------------------- open_pr
def test_opening_the_pull_request_makes_one_draft_on_a_graveyard_branch(env: Env) -> None:
    rite = plan(env)
    out = open_pr(env, rite)
    pr = out["pullRequest"]
    assert out["status"] == "PR_OPEN" and pr["draft"] is True and pr["number"] == 1
    assert pr["branch"].startswith("graveyard/reincarnate/querystring-")
    [made] = env.repo.prs
    assert made["draft"] is True and made["base"] == "main" and made["head"] == pr["branch"]
    # The default branch did not move; the branch has one commit on top of it.
    assert env.repo.refs["main"] == env.repo.commits[env.repo.refs[pr["branch"]]][1]
    tree = env.repo.trees[env.repo.commits[env.repo.refs[pr["branch"]]][0]]
    assert "querystring" not in env.repo.blobs[tree["package.json"]]
    assert (env.rites.get_rite(env.scan_id, rite["riteId"]) or {})["status"] == "PR_OPEN"
    assert ("RitesPrOpened", (1,), {}) in env.metrics


def test_the_pull_request_body_is_sober_and_has_the_required_parts(env: Env) -> None:
    open_pr(env, plan(env))
    text = env.repo.prs[0]["body"]
    for part in (
        "## Remove `querystring@0.2.1`",
        "**Why:**",
        "**Evidence**",
        "**What changed**",
        "**How to test**",
        "**Rollback**",
    ):
        assert part in text
    assert "mortality model v2). Review before merging._" in text
    assert "@" not in text.replace("`querystring@0.2.1`", "")  # no mention
    assert "https://www.npmjs.com/package/querystring" in text


def test_confirming_twice_returns_the_same_pull_request_and_writes_nothing_more(env: Env) -> None:
    rite = plan(env)
    first = open_pr(env, rite)
    writes = len([c for c in env.repo.calls if c.startswith("create_")])
    second = open_pr(env, rite)
    assert second["pullRequest"] == first["pullRequest"]
    assert (
        len([c for c in env.repo.calls if c.startswith("create_")]) == writes
        and len(env.repo.prs) == 1
    )
    assert plan(env)["pullRequest"] == first["pullRequest"] and plan(env)["status"] == "PR_OPEN"


def test_a_retry_after_a_lost_response_finds_the_open_pull_request(env: Env) -> None:
    rite = plan(env)
    open_pr(env, rite)
    env.rites.rites[(env.scan_id, rite["riteId"])]["status"] = "PLANNED"  # the update was lost
    again = open_pr(env, rite)
    assert again["pullRequest"]["number"] == 1 and len(env.repo.prs) == 1


def test_a_plan_the_user_did_not_see_is_refused(env: Env) -> None:
    rite = plan(env)
    assert (
        code_of(
            lambda: ops.do_open_pr(
                env.deps(), scan_id=env.scan_id, rite_id=rite["riteId"], plan_digest="0" * 64
            )
        )
        == "PLAN_CHANGED"
    )
    assert not env.repo.prs


def test_a_repository_off_the_allow_list_gets_no_pull_request(env: Env) -> None:
    rite = plan(env)
    env.params["rites/allowed-repos"] = "someone/else"
    assert code_of(lambda: open_pr(env, rite)) == "REPO_NOT_ALLOWED"
    assert env.repo.calls.count("create_blob") == 0 and not env.repo.prs


def test_the_maintainer_can_stop_pull_requests_and_keep_plans(env: Env) -> None:
    rite = plan(env)
    env.params["rites/pr-enabled"] = "false"
    assert code_of(lambda: open_pr(env, rite)) == "PR_DISABLED"
    assert plan(env)["status"] == "PLANNED"


def test_a_change_on_the_default_branch_makes_the_plan_stale(env: Env) -> None:
    rite = plan(env)
    env.repo.push_to_default("package.json", "{}")
    assert code_of(lambda: open_pr(env, rite)) == "PLAN_STALE"
    assert not env.repo.prs
    assert (env.rites.get_rite(env.scan_id, rite["riteId"]) or {})["status"] == "PR_FAILED"


def test_a_change_elsewhere_does_not_make_the_plan_stale(env: Env) -> None:
    rite = plan(env)
    env.repo.push_to_default("README.md", "hello\n")
    assert open_pr(env, rite)["status"] == "PR_OPEN"


def test_the_hourly_limit_stops_the_next_pull_request(env: Env) -> None:
    env.params["rites/pr-per-hour"] = "1"
    first, second = plan(env), plan(env, PY)
    open_pr(env, first)
    with pytest.raises(RiteError) as info:
        open_pr(env, second)
    assert info.value.code == "RATE_LIMITED" and 0 < (info.value.retry_after or 0) <= 3600
    env.clock += 3600  # the next hour
    assert open_pr(env, second)["status"] == "PR_OPEN"


def test_the_per_repository_limit_applies_too(env: Env) -> None:
    env.params["rites/pr-per-repo-per-hour"] = "1"
    first, second = plan(env), plan(env, PY)
    open_pr(env, first)
    assert code_of(lambda: open_pr(env, second)) == "RATE_LIMITED"


def test_an_existing_branch_with_other_content_is_a_conflict_and_is_not_touched(env: Env) -> None:
    rite = plan(env)
    branch = f"graveyard/reincarnate/querystring-{rite['riteId'][:8]}"
    env.repo.refs[branch] = env.repo.refs["main"]
    assert code_of(lambda: open_pr(env, rite)) == "BRANCH_CONFLICT"
    assert env.repo.refs[branch] == env.repo.refs["main"] and not env.repo.prs


def test_a_branch_left_by_an_earlier_failed_attempt_with_the_same_content_is_reused(
    env: Env,
) -> None:
    rite = plan(env)
    branch = f"graveyard/reincarnate/querystring-{rite['riteId'][:8]}"
    head, tree = env.repo.head("main")
    plan_obj = ops._from_json(env.artefacts.get(ops.plan_key(rite["riteId"])))  # noqa: SLF001
    blobs = [
        {"path": e.path, "mode": e.mode, "type": "blob", "sha": env.repo.create_blob(e.new_text)}
        for e in plan_obj.edits
    ]
    commit = env.repo.create_commit("x", env.repo.create_tree(tree, blobs), head)
    env.repo.refs[branch] = commit
    assert open_pr(env, rite)["pullRequest"]["branch"] == branch


def test_an_unknown_rite_and_bad_ids_are_refused(env: Env) -> None:
    assert (
        code_of(
            lambda: ops.do_open_pr(
                env.deps(), scan_id=env.scan_id, rite_id="a" * 26, plan_digest="0" * 64
            )
        )
        == "NOT_FOUND"
    )
    assert (
        code_of(
            lambda: ops.do_open_pr(
                env.deps(), scan_id="nope", rite_id="a" * 26, plan_digest="0" * 64
            )
        )
        == "INVALID_INPUT"
    )
    assert (
        code_of(
            lambda: ops.do_open_pr(
                env.deps(), scan_id=env.scan_id, rite_id="A!", plan_digest="0" * 64
            )
        )
        == "INVALID_INPUT"
    )
    assert (
        code_of(lambda: ops.do_plan(env.deps(), scan_id=env.scan_id, purl=NPM, rite_type="seal"))
        == "INVALID_INPUT"
    )


def test_the_error_table_is_complete_and_every_status_is_sane() -> None:
    assert len(set(CODES)) == len(CODES)
    for code in CODES:
        assert RiteError(code).status in {400, 403, 404, 409, 422, 429, 500, 503}


# ----------------------------------------------------------- the handler and the code
def test_the_handler_maps_a_refusal_to_a_fixed_code_and_hides_unexpected_errors(env: Env) -> None:
    from workflow import rites

    ok = rites.run(
        {"op": "plan", "scanId": env.scan_id, "purl": NPM, "type": "reincarnate"}, env.deps()
    )
    assert ok["ok"] is True and ok["result"]["riteId"]
    env.scans.put_nodes(env.scan_id, [{**NPM_NODE, "purl": "pkg:npm/axios@1.21.1"}])
    denied = rites.run(
        {
            "op": "plan",
            "scanId": env.scan_id,
            "purl": "pkg:npm/axios@1.21.1",
            "type": "reincarnate",
        },
        env.deps(),
    )
    assert denied == {"ok": False, "status": 422, "code": "NO_ALTERNATIVE", "retryAfter": None}
    assert rites.run({"op": "nope"}, env.deps())["code"] == "INVALID_INPUT"
    env.installed = False
    env.scans.scans[env.scan_id]["source"] = {"type": "github", "repo": "olajaido/haunted-house"}

    def boom(repo):  # type: ignore[no-untyped-def]
        raise KeyError("secret-token-value")

    deps = env.deps()
    deps.api_for = boom
    out = rites.run({"op": "plan", "scanId": env.scan_id, "purl": NPM, "type": "reincarnate"}, deps)
    assert out == {"ok": False, "status": 500, "code": "INTERNAL", "retryAfter": None}
    assert "secret" not in json.dumps(out)


def test_the_rites_code_has_no_merge_no_ready_for_review_and_no_default_branch_write() -> None:
    root = Path(ops.__file__).parent
    text = "\n".join(p.read_text() for p in root.glob("*.py"))
    for forbidden in (
        "/merge",
        "ready_for_review",
        '"draft": False',
        "'draft': False",
        "enable_auto_merge",
        "auto_merge",
    ):
        assert forbidden not in text, forbidden
    assert text.count("create_ref(") >= 1 and "BRANCH.fullmatch(branch)" in text
    assert '"DELETE"' not in text and "PATCH" not in text


def test_no_model_and_no_package_manager_is_used() -> None:
    root = Path(ops.__file__).parent
    text = "\n".join(p.read_text() for p in root.glob("*.py"))
    for forbidden in ("bedrock", "subprocess", "os.system", "import npm", "pip install"):
        assert forbidden not in text, forbidden
