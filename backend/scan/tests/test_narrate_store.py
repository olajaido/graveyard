"""Real-DynamoDB-expression tests of the narrate storage methods (live fix, 2 Dec 2026).

The in-memory fakes were the only tests of these code paths, and they could not see the
bug that killed the live run: the resource-level ``Table.update_item`` was fed
``{"N": ...}`` typed dicts (client-level wire format), so the condition compared a Map
operand and DynamoDB rejected the whole expression. These tests run against moto's
DynamoDB, which parses the same UpdateExpression and ConditionExpression grammar the
service does, so the expressions are tested as they will run.
"""

from __future__ import annotations

import ast
import re
from pathlib import Path
from typing import Any

import boto3
from moto import mock_aws

from scan import store as store_module
from scan.store import BUDGET_TTL_SECONDS, DynamoScanTable, purl_key

NOW = 1_763_000_000
DAY = "20261202"

# The narrate role's inline policy (infra/modules/ai/function.tf, Sid "Table").
NARRATE_ROLE_TF = Path(__file__).resolve().parents[3] / "infra" / "modules" / "ai" / "function.tf"


def _table() -> tuple[DynamoScanTable, list[int]]:
    """A real (moto) table with a movable clock: ``clock[0]`` is the table's now."""
    resource = boto3.resource("dynamodb", region_name="eu-west-2")
    resource.create_table(
        TableName="graveyard-dev-data",
        KeySchema=[
            {"AttributeName": "pk", "KeyType": "HASH"},
            {"AttributeName": "sk", "KeyType": "RANGE"},
        ],
        AttributeDefinitions=[
            {"AttributeName": "pk", "AttributeType": "S"},
            {"AttributeName": "sk", "AttributeType": "S"},
        ],
        BillingMode="PAY_PER_REQUEST",
    )
    clock = [NOW]
    table = DynamoScanTable(resource, "graveyard-dev-data", lambda: clock[0])
    return table, clock


def _raw_item(pk: str, sk: str) -> dict[str, Any]:
    resource = boto3.resource("dynamodb", region_name="eu-west-2")
    item: dict[str, Any] = resource.Table("graveyard-dev-data").get_item(Key={"pk": pk, "sk": sk})[
        "Item"
    ]
    return item


def _budget_item() -> dict[str, Any]:
    return _raw_item("BUDGET#bedrock", f"DAY#{DAY}")


@mock_aws
def test_first_spend_of_the_day_creates_the_counter() -> None:
    table, _clock = _table()
    assert table.try_spend_tokens(DAY, 300, 1000) is True
    item = _budget_item()
    assert int(item["tokens"]) == 300
    assert NOW < item["ttl"] <= NOW + BUDGET_TTL_SECONDS


@mock_aws
def test_spend_within_the_cap_accumulates() -> None:
    table, _clock = _table()
    assert table.try_spend_tokens(DAY, 300, 1000) is True
    assert table.try_spend_tokens(DAY, 700, 1000) is True
    assert int(_budget_item()["tokens"]) == 1000


@mock_aws
def test_spend_exceeding_the_cap_returns_false_and_changes_nothing() -> None:
    table, _clock = _table()
    assert table.try_spend_tokens(DAY, 600, 1000) is True
    assert table.try_spend_tokens(DAY, 500, 1000) is False  # the headroom is 400
    assert int(_budget_item()["tokens"]) == 600
    assert table.try_spend_tokens(DAY, 400, 1000) is True  # exactly the headroom
    assert int(_budget_item()["tokens"]) == 1000


@mock_aws
def test_repeated_small_spends_behave_like_concurrent_writers() -> None:
    """Every conditional write sees the committed value, so N spends of 1 with cap N all
    succeed and a further one fails: the atomicity the cap depends on."""
    table, _clock = _table()
    for _ in range(50):
        assert table.try_spend_tokens(DAY, 1, 50) is True
    assert table.try_spend_tokens(DAY, 1, 50) is False
    assert int(_budget_item()["tokens"]) == 50


@mock_aws
def test_adjust_settles_and_never_goes_negative() -> None:
    table, _clock = _table()
    table.try_spend_tokens(DAY, 300, 1000)
    table.adjust_tokens(DAY, -500)  # the call used far less than the estimate
    assert int(_budget_item()["tokens"]) == 0
    table.adjust_tokens(DAY, 50)
    table.adjust_tokens(DAY, 0)
    assert int(_budget_item()["tokens"]) == 50
    table.adjust_tokens(DAY, 600)
    assert int(_budget_item()["tokens"]) == 650


@mock_aws
def test_adjust_on_a_day_with_no_counter_starts_at_zero() -> None:
    table, _clock = _table()
    table.adjust_tokens(DAY, 10)
    assert int(_budget_item()["tokens"]) == 10


@mock_aws
def test_days_are_independent_counters() -> None:
    table, _clock = _table()
    assert table.try_spend_tokens("20261202", 1000, 1000) is True
    assert table.try_spend_tokens("20261203", 1000, 1000) is True
    assert int(_raw_item("BUDGET#bedrock", "DAY#20261202")["tokens"]) == 1000
    assert int(_raw_item("BUDGET#bedrock", "DAY#20261203")["tokens"]) == 1000


@mock_aws
def test_set_narrative_writes_the_three_fields_onto_the_node() -> None:
    table, _clock = _table()
    table.create_scan("S1", {"scanId": "S1", "status": "RUNNING"})
    table.put_nodes(
        "S1",
        [
            {
                "purl": "pkg:npm/left-pad@1.3.0",
                "state": "dead",
                "deadReason": "score",
                "cursed": False,
                "wounded": False,
                "mortality": 82,
                "confidence": "medium",
                "priority": 70,
            }
        ],
    )
    table.set_narrative("S1", "pkg:npm/left-pad@1.3.0", "It has been quiet.", "model", "n1")
    node = table.get_node("S1", "pkg:npm/left-pad@1.3.0")
    assert node is not None
    assert node["narrative"] == "It has been quiet."
    assert node["narrativeSource"] == "model"
    assert node["narrativeVersion"] == "n1"
    # the item is the put_nodes shape: pk/sk/doc, and a scan-lived ttl
    raw = _raw_item("SCAN#S1", f"NODE#{purl_key('pkg:npm/left-pad@1.3.0')}")
    assert raw["doc"] is not None
    assert "narrative" in raw["doc"]
    # an unknown purl is a no-op, not an error
    table.set_narrative("S1", "pkg:npm/missing@1.0.0", "x", "template", "n1")
    assert table.get_node("S1", "pkg:npm/missing@1.0.0") is None


class _SpyTable:
    """A resource-level Table that records the name of every API the store calls, so
    a test can see PutItem versus BatchWriteItem (the live IAM failure, 3 Dec 2026)."""

    def __init__(self, inner: Any) -> None:
        self._inner = inner
        self.calls: list[str] = []

    def __getattr__(self, name: str) -> Any:
        self.calls.append(name)
        return getattr(self._inner, name)


@mock_aws
def test_set_narrative_uses_one_put_item_and_never_the_batch_writer() -> None:
    """The live Lambda failure: 100/100 narrations succeeded locally (admin) and 0/100
    in the function, because ``set_narrative`` went through ``put_nodes`` ->
    ``batch_writer`` -> ``dynamodb:BatchWriteItem``, which the narrate role is not
    granted (IAM simulator: implicitDeny). The single-node write is one ``put_item``."""
    table, _clock = _table()
    table.create_scan("S1", {"scanId": "S1", "status": "RUNNING"})
    table.put_nodes("S1", [{"purl": "pkg:npm/left-pad@1.3.0", "state": "dead"}])
    spy = _SpyTable(table._table)
    table._table = spy
    table.set_narrative("S1", "pkg:npm/left-pad@1.3.0", "It has been quiet.", "model", "n1")
    assert "put_item" in spy.calls
    assert "batch_writer" not in spy.calls
    node = table.get_node("S1", "pkg:npm/left-pad@1.3.0")
    assert node is not None and node["narrative"] == "It has been quiet."


# ------------------------------------------------- the narrate role's DynamoDB actions


def _actions_the_narrate_store_issues() -> set[str]:
    """The DynamoDB actions the narrate store's methods actually issue, derived from
    the code: walk the bodies of the ``NARRATE_TABLE_METHODS`` of ``DynamoScanTable``
    and map every table-resource call to its API."""
    tree = ast.parse(Path(store_module.__file__).read_text())
    cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "DynamoScanTable")
    actions: set[str] = set()
    for fn in cls.body:
        if not isinstance(fn, ast.FunctionDef) or fn.name not in store_module.NARRATE_TABLE_METHODS:
            continue
        for call in ast.walk(fn):
            if isinstance(call, ast.Call) and isinstance(call.func, ast.Attribute):
                action = store_module._TABLE_CALL_ACTIONS.get(call.func.attr)
                if action is not None:
                    actions.add(action)
    return actions


def _actions_the_narrate_role_grants() -> set[str]:
    """The DynamoDB actions of the narrate role's Table statement (Sid "Table" in
    infra/modules/ai/function.tf)."""
    match = re.search(r'Sid = "Table".*?Action = \[(.*?)\]', NARRATE_ROLE_TF.read_text(), re.S)
    assert match is not None, "the narrate role has a Table statement"
    return set(re.findall(r'"(dynamodb:[A-Za-z]+)"', match.group(1)))


def test_the_narrate_role_grants_exactly_the_actions_the_store_issues() -> None:
    derived = _actions_the_narrate_store_issues()
    # the store itself stays inside its declared set
    assert derived == set(store_module.NARRATE_TABLE_ACTIONS)
    # and the role grants exactly that set - no BatchWriteItem, nothing extra
    granted = _actions_the_narrate_role_grants()
    assert granted == derived
    assert "dynamodb:BatchWriteItem" not in granted


@mock_aws
def test_narration_cache_round_trip_and_expiry() -> None:
    table, clock = _table()
    table.put_narration(
        "pkg:npm/left-pad@1.3.0",
        "abc123",
        {"text": "quiet for years.", "source": "model", "model": "eu.h", "promptVersion": "n1"},
        24 * 3600,
    )
    cached = table.get_narration("pkg:npm/left-pad@1.3.0", "abc123")
    assert cached is not None and cached["text"] == "quiet for years."
    # the case-folded package key: the same package, written differently, finds it
    assert table.get_narration("pkg:npm/LEFT-PAD@1.3.0", "abc123") is not None
    # a different key, and a purl with nothing cached, read as absent
    assert table.get_narration("pkg:npm/left-pad@1.3.0", "other") is None
    assert table.get_narration("pkg:npm/moment@2.29.4", "abc123") is None
    # expiry: the item is past its ttl (DynamoDB has not deleted it yet) - it reads as absent
    clock[0] = NOW + 24 * 3600 + 1
    assert table.get_narration("pkg:npm/left-pad@1.3.0", "abc123") is None
