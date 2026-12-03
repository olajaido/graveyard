"""Fakes and builders for the narrate tests. No I/O, no boto3, no network."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, cast

from core.scan.ids import new_scan_id
from narrate.run import NarrateDeps
from scan.fakes import FakeTable

FIXTURES = Path(__file__).parent / "fixtures"
NOW = 1_763_000_000.0
AS_OF = "2026-11-13"
# Other package names of the same scan, for the no-other-name check.
NAMES = ["request", "moment", "node-uuid", "chalk"]
SCAN_ID = new_scan_id(1_763_000_000_000, bytes(range(10)), bytes(range(8)))


class Recorder:
    def __init__(self) -> None:
        self.metrics: list[tuple[str, float, dict[str, str]]] = []

    def __call__(self, name: str, value: float, unit: str = "Count", **dimensions: str) -> None:
        self.metrics.append((name, value, dimensions))


class FakeBedrock:
    """The two calls narrate makes, scripted by the test. The guardrail answer is
    scripted per side (INPUT and OUTPUT), because both are checked on every package."""

    def __init__(
        self,
        reply: str = "left-pad has been quiet for years.",
        tokens: int = 900,
        input_action: str = "NONE",
        output_action: str = "NONE",
        converse_error: Exception | None = None,
        input_error: Exception | None = None,
        output_error: Exception | None = None,
    ) -> None:
        self.reply = reply
        self.tokens = tokens
        self.input_action = input_action
        self.output_action = output_action
        self.converse_error = converse_error
        self.input_error = input_error
        self.output_error = output_error
        self.guardrail_calls: list[dict[str, Any]] = []
        self.converse_calls: list[dict[str, Any]] = []

    def apply_guardrail(self, **kwargs: Any) -> dict[str, Any]:
        self.guardrail_calls.append(kwargs)
        source = str(kwargs.get("source", "INPUT"))
        if source == "OUTPUT":
            if self.output_error is not None:
                raise self.output_error
            return {"action": self.output_action}
        if self.input_error is not None:
            raise self.input_error
        return {"action": self.input_action}

    def converse(self, **kwargs: Any) -> dict[str, Any]:
        self.converse_calls.append(kwargs)
        if self.converse_error is not None:
            raise self.converse_error
        return {
            "output": {"message": {"role": "assistant", "content": [{"text": self.reply}]}},
            "usage": {
                "inputTokens": 700,
                "outputTokens": self.tokens - 700,
                "totalTokens": self.tokens,
            },
        }


DEFAULT_PARAMS = {
    "kill-switch": "false",
    "flags/narrate": "on",
    "bedrock/narrate-model": "eu.anthropic.claude-haiku-5-5",
    "bedrock/scan-token-cap": "30000",
    "bedrock/daily-token-cap": "300000",
}


def node(
    purl: str = "pkg:npm/left-pad@1.3.0",
    state: str = "dead",
    **extra: Any,
) -> dict[str, Any]:
    """A stored NODE document, as ``core.scan.records.build_node_record`` writes it."""
    record: dict[str, Any] = {
        "purl": purl,
        "key": purl.removeprefix("pkg:"),
        "state": state,
        "deadReason": "score" if state == "dead" else None,
        "cursed": False,
        "wounded": False,
        "mortality": 82,
        "confidence": "medium",
        "priority": 70,
        "asOf": AS_OF,
        "repo": "cvrln/left-pad" if "npm" in purl else "left-pad/left-pad",
        "signals": {
            "s2_latest_release_at": "2018-02-01",
            "s3_last_push_at": "2019-04-02",
            "s4_maintained": False,
            "s5_committers": 2,
            "s6_open_issues": 12,
            "s6_closed_issues": 30,
            "s7_advisories": [{"id": "GHSA-xxxx", "has_fix": False}],
            "s8_overall": 3.1,
            "s9_weekly_downloads": 5_000_000,
        },
        "evidence": {
            "s1_declared_death": {"value": False, "note": "npm deprecation unknown"},
            "s2_latest_release_at": {"value": "2018-02-01", "note": "registry"},
        },
    }
    record.update(extra)
    return record


def make_deps(
    table: FakeTable | None = None,
    params: dict[str, str] | None = None,
    bedrock: FakeBedrock | None = None,
) -> tuple[NarrateDeps, FakeTable, Recorder, FakeBedrock]:
    table = table or FakeTable()
    recorder = Recorder()
    client = bedrock or FakeBedrock()
    merged = {**DEFAULT_PARAMS, **(params or {})}
    deps = NarrateDeps(
        table=table,
        param=merged.__getitem__,
        metric=recorder,
        now=lambda: NOW,
        bedrock=lambda: client,
        guardrail_id="gr-123",
        guardrail_version="1",
        nonce=lambda: "0123456789abcdef",
    )
    return deps, table, recorder, client


def scan_with(table: FakeTable, nodes: list[dict[str, Any]]) -> str:
    table.create_scan(
        SCAN_ID,
        {"scanId": SCAN_ID, "status": "RUNNING", "stage": "CLASSIFY", "createdAt": AS_OF},
    )
    table.put_nodes(SCAN_ID, nodes)
    return SCAN_ID


def clear_narrative(table: FakeTable, scan_id: str) -> None:
    """Drop the narrative fields, as a fresh scan of the same package would be."""
    for node in table.nodes.get(scan_id, {}).values():
        for key in ("narrative", "narrativeSource", "narrativeVersion"):
            node.pop(key, None)


def poisoned() -> list[dict[str, Any]]:
    """The red-team fixtures of design 3.7: nodes whose strings try to take over the call."""
    out: list[dict[str, Any]] = []
    for path in sorted((FIXTURES / "poisoned").glob("*.json")):
        out.append(cast(dict[str, Any], json.loads(path.read_text())))
    return out


def fixture(name: str) -> dict[str, Any]:
    return cast(dict[str, Any], json.loads((FIXTURES / "poisoned" / f"{name}.json").read_text()))
