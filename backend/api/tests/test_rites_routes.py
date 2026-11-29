from __future__ import annotations

import json
from collections.abc import Mapping
from typing import Any

import pytest

from api.handler import dispatch
from api.routes import ApiDeps
from api.tests.contract import check_schema
from api.tests.test_api import body_of, make, post, started

PURL = "pkg:npm/querystring@0.2.1"
DIGEST = "a" * 64
RITE = "a" * 26


class FakeRites:
    def __init__(self, reply: Mapping[str, Any] | None = None, fail: bool = False) -> None:
        self.calls: list[Mapping[str, Any]] = []
        self.reply = reply if reply is not None else {"ok": True, "result": {"riteId": RITE}}
        self.fail = fail

    def invoke(self, payload: Mapping[str, Any]) -> Mapping[str, Any]:
        if self.fail:
            raise RuntimeError("lambda down")
        self.calls.append(payload)
        return self.reply


def wired(
    params: dict[str, str] | None = None, rites: FakeRites | None = None
) -> tuple[ApiDeps, str, FakeRites]:
    deps, _table, _runner = make({"flags/rites": "on", **(params or {})})
    fake = rites or FakeRites()
    deps.rites = fake
    return deps, started(deps), fake


def call(
    deps: ApiDeps, key: str, scan_id: str, body: object, rite: str = RITE, raw: bool = False
) -> dict[str, Any]:
    return dispatch(
        {
            "routeKey": key,
            "pathParameters": {"scanId": scan_id, "riteId": rite},
            "body": body if raw else json.dumps(body),
        },
        deps,
    )


PLAN = "POST /v1/scans/{scanId}/rites"
PR = "POST /v1/scans/{scanId}/rites/{riteId}/pull-request"


def test_features_lists_every_flag_and_only_the_set_ones_are_true() -> None:
    deps, _t, _r = make({"flags/rites": "on", "flags/seal": "yes"})
    out = body_of(dispatch({"routeKey": "GET /v1/features"}, deps))
    assert out["flags"]["rites"] is True and out["flags"]["seal"] is False
    assert set(out["flags"]) == {
        "rites",
        "seal",
        "narrate",
        "report",
        "upload",
        "vigil",
        "seance",
        "necromancy",
        "vigil-schedule",
    }
    assert check_schema("Features", out) == []


def test_features_fail_closed_when_ssm_is_unreadable() -> None:
    deps, _t, _r = make()
    deps.param = lambda name: (_ for _ in ()).throw(RuntimeError("down"))
    assert not any(body_of(dispatch({"routeKey": "GET /v1/features"}, deps))["flags"].values())


@pytest.mark.parametrize("key", [PLAN, PR])
def test_with_the_flag_off_both_routes_are_404_as_if_they_did_not_exist(key: str) -> None:
    deps, scan_id, fake = wired({"flags/rites": "off"})
    out = call(deps, key, scan_id, {"purl": PURL, "type": "reincarnate"})
    assert out["statusCode"] == 404 and body_of(out)["detail"] == "No such route."
    assert fake.calls == []


@pytest.mark.parametrize("key", [PLAN, PR])
def test_the_kill_switch_pauses_rites(key: str) -> None:
    deps, scan_id, fake = wired()
    deps.param = {"flags/rites": "on", "kill-switch": "true"}.__getitem__
    assert call(deps, key, scan_id, {})["statusCode"] == 503 and fake.calls == []


def test_an_unreadable_kill_switch_pauses_rites_too() -> None:
    deps, scan_id, fake = wired()
    real = deps.param
    deps.param = lambda n: (_ for _ in ()).throw(RuntimeError()) if n == "kill-switch" else real(n)
    assert call(deps, PLAN, scan_id, {"purl": PURL, "type": "reincarnate"})["statusCode"] == 503


def test_the_plan_route_passes_the_validated_request_to_the_rites_function() -> None:
    deps, scan_id, fake = wired()
    out = call(deps, PLAN, scan_id, {"purl": PURL, "type": "reincarnate"})
    assert out["statusCode"] == 200 and body_of(out) == {"riteId": RITE}
    assert fake.calls == [{"op": "plan", "scanId": scan_id, "purl": PURL, "type": "reincarnate"}]


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"purl": PURL},
        {"purl": PURL, "type": "seal"},
        {"purl": "not-a-purl", "type": "reincarnate"},
        {"purl": 5, "type": "reincarnate"},
        {"purl": PURL, "type": "reincarnate", "repo": "a/b"},
        [1],
    ],
)
def test_the_plan_route_refuses_a_bad_body_and_never_takes_a_repo(body: object) -> None:
    deps, scan_id, fake = wired()
    assert call(deps, PLAN, scan_id, body)["statusCode"] == 400 and fake.calls == []


def test_an_unknown_scan_and_a_huge_body_and_bad_json() -> None:
    deps, scan_id, fake = wired()
    assert call(deps, PLAN, "x" * 10, {"purl": PURL, "type": "reincarnate"})["statusCode"] == 404
    assert call(deps, PLAN, scan_id, "x" * 5000, raw=True)["statusCode"] == 413
    assert call(deps, PLAN, scan_id, "{", raw=True)["statusCode"] == 400
    assert fake.calls == []


def test_the_pull_request_route_needs_confirm_true_and_the_digest() -> None:
    deps, scan_id, fake = wired()
    for body in (
        {},
        {"confirm": False, "planDigest": DIGEST},
        {"confirm": "true", "planDigest": DIGEST},
        {"confirm": True},
        {"confirm": True, "planDigest": 5},
        {"confirm": True, "planDigest": DIGEST, "repo": "a/b"},
    ):
        assert call(deps, PR, scan_id, body)["statusCode"] == 400
    assert fake.calls == []
    out = call(deps, PR, scan_id, {"confirm": True, "planDigest": DIGEST})
    assert out["statusCode"] == 200
    assert fake.calls == [
        {"op": "open_pr", "scanId": scan_id, "riteId": RITE, "planDigest": DIGEST}
    ]


@pytest.mark.parametrize(
    ("code", "status"),
    [
        ("REPO_NOT_ALLOWED", 403),
        ("PLAN_STALE", 409),
        ("PLAN_CHANGED", 409),
        ("RATE_LIMITED", 429),
        ("APP_NOT_INSTALLED", 422),
        ("CALL_SITES_FOUND", 422),
        ("NOT_FOUND", 404),
        ("PR_DISABLED", 503),
    ],
)
def test_a_refusal_becomes_a_problem_with_its_fixed_code_and_text(code: str, status: int) -> None:
    deps, scan_id, _ = wired(
        rites=FakeRites({"ok": False, "status": 500, "code": code, "retryAfter": 120})
    )
    out = call(deps, PR, scan_id, {"confirm": True, "planDigest": DIGEST})
    body = body_of(out)
    assert out["statusCode"] == status and body["code"] == code and body["status"] == status
    assert check_schema("Problem", body) == []
    assert ("retry-after" in out["headers"]) == (code == "RATE_LIMITED")


def test_an_unknown_code_and_an_unreachable_function_never_leak_anything() -> None:
    deps, scan_id, _ = wired(
        rites=FakeRites({"ok": False, "code": "SOMETHING <script>", "status": 200})
    )
    out = call(deps, PR, scan_id, {"confirm": True, "planDigest": DIGEST})
    assert (
        out["statusCode"] == 500
        and body_of(out)["code"] == "INTERNAL"
        and "script" not in out["body"]
    )
    deps, scan_id, _ = wired(rites=FakeRites(fail=True))
    assert call(deps, PLAN, scan_id, {"purl": PURL, "type": "reincarnate"})["statusCode"] == 503


def test_without_a_rites_function_wired_the_routes_do_not_exist() -> None:
    deps, _t, _r = make({"flags/rites": "on"})
    scan_id = started(deps)
    assert call(deps, PLAN, scan_id, {"purl": PURL, "type": "reincarnate"})["statusCode"] == 404


def test_the_scan_routes_are_untouched_by_the_flag() -> None:
    deps, _t, _r = make()
    assert (
        post(deps, {"source": {"type": "github", "repo": "olajaido/haunted-house"}})["statusCode"]
        == 202
    )


def test_a_plan_and_a_pull_request_result_conform_to_the_contract(tmp_path: object) -> None:
    from rites import ops
    from rites.tests.conftest import NPM_NODE, Env

    env = Env()
    plan = ops.do_plan(
        env.deps(), scan_id=env.scan_id, purl=str(NPM_NODE["purl"]), rite_type="reincarnate"
    )
    assert check_schema("RitePlan", json.loads(json.dumps(plan))) == []
    result = ops.do_open_pr(
        env.deps(), scan_id=env.scan_id, rite_id=plan["riteId"], plan_digest=plan["planDigest"]
    )
    assert check_schema("RitePrResult", json.loads(json.dumps(result))) == []
    assert (
        check_schema(
            "RitePlan",
            json.loads(
                json.dumps(
                    ops.do_plan(
                        env.deps(),
                        scan_id=env.scan_id,
                        purl=str(NPM_NODE["purl"]),
                        rite_type="reincarnate",
                    )
                )
            ),
        )
        == []
    )
    assert (
        check_schema("RitePlan", json.loads(json.dumps(plan | {"extra": 1}))) != []
    )  # the checker can fail


def test_the_openapi_rite_error_codes_match_the_code() -> None:
    import yaml

    from api.tests.contract import SPEC_PATH
    from rites.errors import CODES

    spec = yaml.safe_load(SPEC_PATH.read_text())
    assert tuple(spec["components"]["schemas"]["RiteErrorCode"]["enum"]) == CODES
