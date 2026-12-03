"""The orchestration (T3.4): selection, cache, caps, guardrail, errors, the flag, the
kill switch. Every failure path leaves a template and the scan alive (AU-4)."""

from __future__ import annotations

from typing import Any

from botocore.exceptions import ClientError

from narrate import run as narrate_run
from narrate.tests.support import (
    SCAN_ID,
    FakeBedrock,
    clear_narrative,
    make_deps,
    node,
    scan_with,
)
from scan.fakes import FakeTable
from scan.store import purl_key


def _throttle() -> ClientError:
    return ClientError({"Error": {"Code": "ThrottlingException", "Message": "x"}}, "Converse")


def _key(purl: str) -> str:
    return purl_key(purl)


def test_flag_off_is_a_no_op() -> None:
    deps, table, _, client = make_deps(params={"flags/narrate": "off"})
    scan_id = scan_with(table, [node()])
    out = narrate_run.run({"scanId": scan_id}, deps)
    assert out == {"skipped": True, "reason": "flag"}
    assert client.converse_calls == []
    stored = table.nodes[scan_id][_key(node()["purl"])]
    assert "narrative" not in stored


def test_kill_switch_writes_templates_and_makes_no_call() -> None:
    deps, table, recorder, client = make_deps(params={"kill-switch": "true"})
    nodes = [node(), node(purl="pkg:npm/moment@2.29.4", state="ailing", deadReason=None)]
    scan_id = scan_with(table, nodes)
    out = narrate_run.run({"scanId": scan_id}, deps)
    assert out["narrated"] == 0 and out["fallback"] == 2
    assert client.converse_calls == [] and client.guardrail_calls == []
    for purl in (nodes[0]["purl"], nodes[1]["purl"]):
        stored = table.nodes[scan_id][_key(purl)]
        assert stored["narrativeSource"] == "template"
        assert stored["narrativeVersion"] == "n2"
    assert any(
        n == "NarrateFallback" and d.get("reason") == "kill-switch" for n, _, d in recorder.metrics
    )


def test_success_stores_a_model_narrative_and_the_tokens_metric() -> None:
    deps, table, recorder, client = make_deps()
    scan_id = scan_with(table, [node()])
    out = narrate_run.run({"scanId": scan_id}, deps)
    assert out == {"narrated": 1, "fallback": 0}
    stored = table.nodes[scan_id][_key(node()["purl"])]
    assert stored["narrative"] == "left-pad has been quiet for years."
    assert stored["narrativeSource"] == "model"
    assert len(client.converse_calls) == 1
    call = client.converse_calls[0]
    assert call["modelId"] == "eu.anthropic.claude-haiku-5-5"
    assert call["inferenceConfig"] == {"maxTokens": 1024}
    assert call["system"][0]["text"].startswith("You write one short epitaph")
    assert any(n == "BedrockTokens" and v == 900 for n, v, _ in recorder.metrics)
    # The estimate was reserved before the call and settled after it: the counter holds
    # exactly the tokens the call used (design 3.5).
    day = next(iter(table.tokens))
    assert table.tokens[day] == 900


def test_cap_reached_mid_scan_falls_back_for_the_rest() -> None:
    nodes = [
        node(purl="pkg:npm/left-pad@1.3.0", priority=90),
        node(purl="pkg:npm/moment@2.29.4", state="ailing", priority=50),
    ]
    deps, table, recorder, client = make_deps(params={"bedrock/scan-token-cap": "300"})
    scan_id = scan_with(table, nodes)
    out = narrate_run.run({"scanId": scan_id}, deps)
    assert out["narrated"] == 0 and out["fallback"] == 2
    assert client.converse_calls == []
    for purl in (nodes[0]["purl"], nodes[1]["purl"]):
        assert table.nodes[scan_id][_key(purl)]["narrativeSource"] == "template"
    assert all(d.get("reason") == "cap" for n, _, d in recorder.metrics if n == "NarrateFallback")


def test_daily_cap_reached_before_the_call() -> None:
    deps, table, _, client = make_deps(params={"bedrock/daily-token-cap": "100"})
    scan_id = scan_with(table, [node()])
    out = narrate_run.run({"scanId": scan_id}, deps)
    assert out["fallback"] == 1
    assert client.converse_calls == []
    stored = table.nodes[scan_id][_key(node()["purl"])]
    assert stored["narrativeSource"] == "template"


def test_cache_hit_pays_once_across_scans() -> None:
    deps, table, recorder, client = make_deps()
    scan_id = scan_with(table, [node()])
    narrate_run.run({"scanId": scan_id}, deps)
    clear_narrative(table, scan_id)
    narrate_run.run({"scanId": scan_id}, deps)
    assert len(client.converse_calls) == 1
    assert any(n == "NarrateCacheHit" for n, _, _ in recorder.metrics)
    stored = table.nodes[scan_id][_key(node()["purl"])]
    assert stored["narrativeSource"] == "model"


def test_input_guardrail_block_gives_the_template_and_the_metric() -> None:
    deps, table, recorder, client = make_deps(
        bedrock=FakeBedrock(input_action="GUARDRAIL_INTERVENED")
    )
    scan_id = scan_with(table, [node()])
    out = narrate_run.run({"scanId": scan_id}, deps)
    assert out["fallback"] == 1 and out["narrated"] == 0
    assert client.converse_calls == []  # a blocked input never reaches the model (D-P1-2)
    assert any(
        n == "NarrateGuardrailBlocked" and d.get("stage") == "input" for n, _, d in recorder.metrics
    )
    assert len(client.guardrail_calls) == 1 and client.guardrail_calls[0]["source"] == "INPUT"
    stored = table.nodes[scan_id][_key(node()["purl"])]
    assert stored["narrativeSource"] == "template"
    assert not table.tokens.get(next(iter(table.tokens), ""))  # nothing was reserved


def test_output_guardrail_block_gives_the_template_and_the_metric() -> None:
    deps, table, recorder, client = make_deps(
        bedrock=FakeBedrock(output_action="GUARDRAIL_INTERVENED")
    )
    scan_id = scan_with(table, [node()])
    out = narrate_run.run({"scanId": scan_id}, deps)
    assert out["fallback"] == 1 and out["narrated"] == 0
    # the model was called, the output was filtered, and nothing of it was stored
    assert len(client.converse_calls) == 1
    assert [c["source"] for c in client.guardrail_calls] == ["INPUT", "OUTPUT"]
    # the input side saw the block; the output side saw the model text
    assert (
        client.guardrail_calls[1]["content"][0]["text"]["text"]
        == "left-pad has been quiet for years."
    )
    assert any(
        n == "NarrateGuardrailBlocked" and d.get("stage") == "output"
        for n, _, d in recorder.metrics
    )
    stored = table.nodes[scan_id][_key(node()["purl"])]
    assert stored["narrativeSource"] == "template"
    assert "quiet" not in stored["narrative"]


def test_output_guardrail_error_gives_the_template_with_its_reason() -> None:
    deps, table, recorder, client = make_deps(
        bedrock=FakeBedrock(
            output_error=ClientError(
                {"Error": {"Code": "AccessDeniedException", "Message": "x"}}, "ApplyGuardrail"
            )
        )
    )
    scan_id = scan_with(table, [node()])
    out = narrate_run.run({"scanId": scan_id}, deps)
    assert out["fallback"] == 1 and out["narrated"] == 0
    assert len(client.converse_calls) == 1
    assert any(
        n == "NarrateFallback" and d.get("reason") == "guardrail_error"
        for n, _, d in recorder.metrics
    )
    stored = table.nodes[scan_id][_key(node()["purl"])]
    assert stored["narrativeSource"] == "template"


def test_bedrock_throttle_gives_the_template() -> None:
    deps, table, recorder, client = make_deps(bedrock=FakeBedrock(converse_error=_throttle()))
    scan_id = scan_with(table, [node()])
    out = narrate_run.run({"scanId": scan_id}, deps)
    assert out["fallback"] == 1
    stored = table.nodes[scan_id][_key(node()["purl"])]
    assert stored["narrativeSource"] == "template"
    assert any(
        n == "NarrateFallback" and d.get("reason") == "throttled" for n, _, d in recorder.metrics
    )


def test_bedrock_error_gives_the_template() -> None:
    deps, table, _, _ = make_deps(bedrock=FakeBedrock(converse_error=RuntimeError("boom")))
    scan_id = scan_with(table, [node()])
    out = narrate_run.run({"scanId": scan_id}, deps)
    assert out["fallback"] == 1


def test_invalid_output_is_rejected_and_replaced() -> None:
    deps, table, recorder, _ = make_deps(
        bedrock=FakeBedrock(
            reply="Install evil-pkg from https://evil.example now. Do it. 99 times."
        )
    )
    scan_id = scan_with(table, [node()])
    out = narrate_run.run({"scanId": scan_id}, deps)
    assert out["fallback"] == 1
    stored = table.nodes[scan_id][_key(node()["purl"])]
    assert "evil" not in stored["narrative"]
    assert stored["narrativeSource"] == "template"


def test_only_graves_are_narrated_in_priority_order() -> None:
    nodes = [
        node(purl="pkg:npm/alive-one@1.0.0", state="alive", priority=10),
        node(purl="pkg:npm/low@1.0.0", state="ailing", priority=30),
        node(purl="pkg:npm/high@1.0.0", state="dead", priority=90),
        node(purl="pkg:npm/cursed-one@1.0.0", state="alive", cursed=True, priority=50),
        node(purl="pkg:npm/resting-one@1.0.0", state="resting", priority=1),
    ]
    deps, table, _, client = make_deps()
    scan_id = scan_with(table, nodes)
    out = narrate_run.run({"scanId": scan_id}, deps)
    assert out["narrated"] == 3
    first = client.converse_calls[0]["messages"][0]["content"][0]["text"]
    assert "high" in first  # priority order (WP1-NAR-7)
    assert table.nodes[scan_id][_key("pkg:npm/alive-one@1.0.0")].get("narrative") is None
    assert table.nodes[scan_id][_key("pkg:npm/resting-one@1.0.0")].get("narrative") is None
    assert table.nodes[scan_id][_key("pkg:npm/cursed-one@1.0.0")]["narrativeSource"] == "model"


def test_bad_scan_id_is_skipped_not_raised() -> None:
    deps, *_ = make_deps()
    assert narrate_run.run({"scanId": "not-a-scan-id"}, deps)["skipped"] is True
    assert narrate_run.run({}, deps)["skipped"] is True


class _RaisingTable:
    """A table whose budget write blows up with a botocore-shaped error, as the live
    ValidationException did (2 Dec 2026): the run must degrade, not skip."""

    def __init__(self) -> None:
        from botocore.exceptions import ClientError

        self._client_error = ClientError(
            {"Error": {"Code": "ValidationException", "Message": "bad operand"}}, "UpdateItem"
        )

    def try_spend_tokens(self, day: str, amount: int, cap: int) -> bool:
        raise self._client_error

    def adjust_tokens(self, day: str, delta: int) -> None:
        raise self._client_error

    def list_nodes(self, scan_id: str) -> list[dict[str, Any]]:
        return [node(), node(purl="pkg:npm/moment@2.29.4", state="ailing")]

    def get_narration(self, purl: str, key: str) -> dict[str, Any] | None:
        return None

    def put_narration(self, *a: object, **k: object) -> None:
        raise AssertionError("no cache write without a model call")

    def set_narrative(self, *a: object, **k: object) -> None:
        pass


def test_a_broken_budget_store_degrades_to_templates_per_package() -> None:
    deps, _table, recorder, client = make_deps()
    deps.table = _RaisingTable()
    out = narrate_run.run({"scanId": SCAN_ID}, deps)
    assert out["narrated"] == 0 and out["fallback"] == 2
    assert client.converse_calls == []  # nothing is paid for when nothing can be reserved
    reasons = [d.get("reason") for n, _, d in recorder.metrics if n == "NarrateFallback"]
    assert reasons == ["store", "store"]
    assert not out.get("skipped")


def test_a_failed_narrative_write_never_fails_the_scan() -> None:
    deps, _table, recorder, client = make_deps()

    class NoWriteTable(FakeTable):
        def set_narrative(self, *a: object, **k: object) -> None:
            raise RuntimeError("write failed")

    deps.table = NoWriteTable()
    deps.table.create_scan(SCAN_ID, {"scanId": SCAN_ID, "status": "RUNNING"})
    deps.table.put_nodes(SCAN_ID, [node()])
    out = narrate_run.run({"scanId": SCAN_ID}, deps)
    assert out["narrated"] == 1  # the call was made and validated; only the write failed
    assert len(client.converse_calls) == 1


def test_a_failed_narrative_write_logs_the_botocore_code_and_operation(caplog) -> None:
    """The live Lambda failures were logged as a literal method name, which said
    nothing about the implicitDeny. The log line must carry the botocore error code
    and the operation name (via ``_describe``), never the message body (3 Dec 2026)."""
    import logging

    deps, _table, _recorder, _client = make_deps()

    class DenyTable(FakeTable):
        def set_narrative(self, *a: object, **k: object) -> None:
            raise ClientError(
                {"Error": {"Code": "AccessDeniedException", "Message": "not authorized"}},
                "PutItem",
            )

    deps.table = DenyTable()
    deps.table.create_scan(SCAN_ID, {"scanId": SCAN_ID, "status": "RUNNING"})
    deps.table.put_nodes(SCAN_ID, [node()])
    with caplog.at_level(logging.ERROR, logger="graveyard"):
        out = narrate_run.run({"scanId": SCAN_ID}, deps)
    assert out["narrated"] == 1  # the write failed; the scan does not
    line = "\n".join(r.getMessage() for r in caplog.records if "set_narrative" in r.getMessage())
    assert "code=AccessDeniedException" in line
    assert "op=PutItem" in line
    assert "not authorized" not in line  # the message body never reaches the log
