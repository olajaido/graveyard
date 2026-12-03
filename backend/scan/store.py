"""The table and the artefacts bucket (SB-DATA-2 to SB-DATA-4).

Items hold ints, strings, bools and small maps natively. Anything with floats (nodes, the
autopsy cache) is stored as a JSON string in ``doc``, because DynamoDB takes no floats.
"""

from __future__ import annotations

import json
import time
from collections.abc import Callable, Mapping, Sequence
from typing import Any, Final, Protocol

from core.purl import package_key, parse_purl

SCAN_TTL_SECONDS: Final = 30 * 24 * 3600
AUTOPSY_TTL_SECONDS: Final = 24 * 3600
NARRATION_TTL_SECONDS: Final = 24 * 3600
# The DynamoDB actions the narrate store issues (the methods of ``NarrateStore`` on
# ``DynamoScanTable``: get_node, list_nodes, set_narrative, get_narration,
# put_narration, try_spend_tokens, adjust_tokens). The narrate role's Table statement
# is pinned to exactly this set by scan/tests/test_narrate_store.py: after the live
# IAM failure of 3 Dec 2026 (set_narrative reached the table through ``batch_writer``,
# which the role was never granted), set_narrative writes its single node with one
# ``put_item`` - the same item shape as ``put_nodes`` - so the role needs no
# ``dynamodb:BatchWriteItem``.
NARRATE_TABLE_ACTIONS: Final = (
    "dynamodb:GetItem",
    "dynamodb:PutItem",
    "dynamodb:Query",
    "dynamodb:UpdateItem",
)
# The DynamoScanTable methods the narrate task calls, directly or through each other.
NARRATE_TABLE_METHODS: Final = (
    "get_node",
    "list_nodes",
    "set_narrative",
    "get_narration",
    "put_narration",
    "try_spend_tokens",
    "adjust_tokens",
)
# The table-client method each DynamoDB API call maps to (the pin test walks these
# methods' bodies with ``ast`` and compares with NARRATE_TABLE_ACTIONS).
_TABLE_CALL_ACTIONS: Final = {
    "get_item": "dynamodb:GetItem",
    "query": "dynamodb:Query",
    "put_item": "dynamodb:PutItem",
    "update_item": "dynamodb:UpdateItem",
    "batch_writer": "dynamodb:BatchWriteItem",
    "batch_get_item": "dynamodb:BatchGetItem",
}
BUDGET_TTL_SECONDS: Final = 3 * 24 * 3600
UPDATABLE_META: Final = frozenset(
    {"status", "stage", "counts", "partial", "modelVersion", "errorCode", "updatedAt", "services"}
)
_BATCH_GET: Final = 100
_MAX_UNPROCESSED_ROUNDS: Final = 5

type Doc = dict[str, Any]
type Clock = Callable[[], int]


def now_seconds() -> int:
    return int(time.time())


def purl_key(purl: str) -> str:
    """The case-folded package key used in item keys, so one package has one item."""
    return package_key(parse_purl(purl))


# ------------------------------------------------------------------------ artefact keys


def scan_prefix(scan_id: str) -> str:
    return f"scans/{scan_id}/"


def manifest_key(scan_id: str, index: int, name: str) -> str:
    return f"{scan_prefix(scan_id)}manifests/{index}/{name}"


def services_key(scan_id: str) -> str:
    return f"{scan_prefix(scan_id)}services.json"


def sbom_key(scan_id: str, index: int) -> str:
    return f"{scan_prefix(scan_id)}sbom/{index}.cdx.json"


def purls_key(scan_id: str) -> str:
    return f"{scan_prefix(scan_id)}purls.json"


def nodes_key(scan_id: str) -> str:
    return f"{scan_prefix(scan_id)}nodes.json"


# --------------------------------------------------------------------------- protocols


class Artefacts(Protocol):
    def put(self, key: str, body: bytes) -> None: ...

    def get(self, key: str) -> bytes: ...


class ScanTable(Protocol):
    def create_scan(self, scan_id: str, meta: Mapping[str, Any]) -> None: ...

    def update_scan(self, scan_id: str, **attrs: Any) -> None: ...

    def get_scan(self, scan_id: str) -> Doc | None: ...

    def put_nodes(self, scan_id: str, records: Sequence[Mapping[str, Any]]) -> None: ...

    def get_node(self, scan_id: str, purl: str) -> Doc | None: ...

    def list_nodes(self, scan_id: str) -> list[Doc]: ...

    def get_autopsies(self, purls: Sequence[str]) -> dict[str, Doc]: ...

    def put_autopsy(self, purl: str, doc: Mapping[str, Any]) -> None: ...


class NarrateStore(Protocol):
    """What the narrate task needs of the table (weekend-p1 design 3.6): the nodes of a
    scan, the narration cache (``PKG#<purl>`` / ``NARR#<hash>``, 24 h), the node-narrative
    write and the daily Bedrock token counter (``BUDGET#bedrock`` / ``DAY#<yyyymmdd>``)."""

    def list_nodes(self, scan_id: str) -> list[Doc]: ...

    def set_narrative(
        self, scan_id: str, purl: str, text: str, source: str, version: str
    ) -> None: ...

    def get_narration(self, purl: str, key: str) -> Doc | None: ...

    def put_narration(
        self, purl: str, key: str, doc: Mapping[str, Any], ttl_seconds: int
    ) -> None: ...

    def try_spend_tokens(self, day: str, amount: int, cap: int) -> bool: ...

    def adjust_tokens(self, day: str, delta: int) -> None: ...


# ---------------------------------------------------------------------------- boto3


class S3Artefacts:
    def __init__(self, client: Any, bucket: str) -> None:
        self._client = client
        self._bucket = bucket

    def put(self, key: str, body: bytes) -> None:
        self._client.put_object(
            Bucket=self._bucket, Key=key, Body=body, ServerSideEncryption="aws:kms"
        )

    def get(self, key: str) -> bytes:
        data: bytes = self._client.get_object(Bucket=self._bucket, Key=key)["Body"].read()
        return data


class DynamoScanTable:
    """``resource`` is ``boto3.resource("dynamodb")``; ``table_name`` comes from the caller."""

    def __init__(self, resource: Any, table_name: str, clock: Clock = now_seconds) -> None:
        self._resource = resource
        self._name = table_name
        self._table = resource.Table(table_name)
        self._clock = clock

    # scan META
    def create_scan(self, scan_id: str, meta: Mapping[str, Any]) -> None:
        item = {
            **meta,
            "pk": f"SCAN#{scan_id}",
            "sk": "META",
            "ttl": self._clock() + SCAN_TTL_SECONDS,
        }
        self._table.put_item(Item=item, ConditionExpression="attribute_not_exists(pk)")

    def update_scan(self, scan_id: str, **attrs: Any) -> None:
        unknown = set(attrs) - UPDATABLE_META
        if unknown or not attrs:
            raise ValueError("unsupported scan attributes")
        names = {f"#a{i}": name for i, name in enumerate(attrs)}
        values = {f":v{i}": value for i, value in enumerate(attrs.values())}
        expression = "SET " + ", ".join(f"#a{i} = :v{i}" for i in range(len(attrs)))
        self._table.update_item(
            Key={"pk": f"SCAN#{scan_id}", "sk": "META"},
            UpdateExpression=expression,
            ExpressionAttributeNames=names,
            ExpressionAttributeValues=values,
            ConditionExpression="attribute_exists(pk)",
        )

    def get_scan(self, scan_id: str) -> Doc | None:
        item = self._table.get_item(Key={"pk": f"SCAN#{scan_id}", "sk": "META"}).get("Item")
        return self._live(item)

    # nodes
    def put_nodes(self, scan_id: str, records: Sequence[Mapping[str, Any]]) -> None:
        ttl = self._clock() + SCAN_TTL_SECONDS
        with self._table.batch_writer(overwrite_by_pkeys=["pk", "sk"]) as batch:
            for record in records:
                batch.put_item(
                    Item={
                        "pk": f"SCAN#{scan_id}",
                        "sk": f"NODE#{purl_key(record['purl'])}",
                        "doc": json.dumps(record, separators=(",", ":")),
                        "ttl": ttl,
                    }
                )

    def get_node(self, scan_id: str, purl: str) -> Doc | None:
        key = {"pk": f"SCAN#{scan_id}", "sk": f"NODE#{purl_key(purl)}"}
        item = self._live(self._table.get_item(Key=key).get("Item"))
        return None if item is None else json.loads(item["doc"])

    def list_nodes(self, scan_id: str) -> list[Doc]:
        nodes: list[Doc] = []
        kwargs: dict[str, Any] = {
            "KeyConditionExpression": "pk = :pk AND begins_with(sk, :sk)",
            "ExpressionAttributeValues": {":pk": f"SCAN#{scan_id}", ":sk": "NODE#"},
        }
        while True:
            page = self._table.query(**kwargs)
            for item in page.get("Items", []):
                if self._live(item) is not None:
                    nodes.append(json.loads(item["doc"]))
            last = page.get("LastEvaluatedKey")
            if not last:
                return nodes
            kwargs["ExclusiveStartKey"] = last

    # autopsy cache
    def get_autopsies(self, purls: Sequence[str]) -> dict[str, Doc]:
        """Cached results by input purl. A missing or expired item is simply absent."""
        by_key = {purl_key(p): p for p in purls}
        keys = [{"pk": f"PKG#{k}", "sk": "AUTOPSY#v1"} for k in by_key]
        found: dict[str, Doc] = {}
        for start in range(0, len(keys), _BATCH_GET):
            pending: Any = {self._name: {"Keys": keys[start : start + _BATCH_GET]}}
            for _ in range(_MAX_UNPROCESSED_ROUNDS):
                response = self._resource.batch_get_item(RequestItems=pending)
                for item in response["Responses"].get(self._name, []):
                    if self._live(item) is not None:
                        found[by_key[item["pk"].removeprefix("PKG#")]] = json.loads(item["doc"])
                pending = response.get("UnprocessedKeys")
                if not pending:
                    break
        return found

    def put_autopsy(self, purl: str, doc: Mapping[str, Any]) -> None:
        self._table.put_item(
            Item={
                "pk": f"PKG#{purl_key(purl)}",
                "sk": "AUTOPSY#v1",
                "doc": json.dumps(doc, separators=(",", ":")),
                "ttl": self._clock() + AUTOPSY_TTL_SECONDS,
            }
        )

    def _live(self, item: Doc | None) -> Doc | None:
        """TTL deletion can lag, so an expired item is treated as absent (SB-DATA-3)."""
        if item is None or int(item.get("ttl", 0)) <= self._clock():
            return None
        return item

    # ------------------------------------------------------- narrate (weekend-p1 3.6)
    def set_narrative(self, scan_id: str, purl: str, text: str, source: str, version: str) -> None:
        """Write the narrative onto the node document. The node is read, the three
        fields are added and the whole document is written back under the same key,
        with one ``put_item`` - never ``put_nodes``/``batch_writer`` (a BatchWriteItem
        the narrate role is not granted, the live Lambda failure of 3 Dec 2026; the
        same pk/sk/doc/ttl item shape as ``put_nodes``)."""
        node = self.get_node(scan_id, purl)
        if node is None:
            return
        node["narrative"] = text
        node["narrativeSource"] = source
        node["narrativeVersion"] = version
        self._table.put_item(
            Item={
                "pk": f"SCAN#{scan_id}",
                "sk": f"NODE#{purl_key(purl)}",
                "doc": json.dumps(node, separators=(",", ":")),
                "ttl": self._clock() + SCAN_TTL_SECONDS,
            }
        )

    def get_narration(self, purl: str, key: str) -> Doc | None:
        item = self._live(
            self._table.get_item(Key={"pk": f"PKG#{purl_key(purl)}", "sk": f"NARR#{key}"}).get(
                "Item"
            )
        )
        if item is None:
            return None
        doc: Doc = json.loads(item["doc"])
        doc["ttl"] = int(item.get("ttl", 0))
        return doc

    def put_narration(self, purl: str, key: str, doc: Mapping[str, Any], ttl_seconds: int) -> None:
        self._table.put_item(
            Item={
                "pk": f"PKG#{purl_key(purl)}",
                "sk": f"NARR#{key}",
                "doc": json.dumps(dict(doc), separators=(",", ":")),
                "ttl": self._clock() + ttl_seconds,
            }
        )

    def try_spend_tokens(self, day: str, amount: int, cap: int) -> bool:
        """Atomically reserve ``amount`` of the daily token counter, or learn the cap is
        reached (WP1-NAR-7).

        The values are plain Python ints, never ``{"N": ...}`` typed dicts: with the
        resource-level ``Table.update_item`` a typed dict becomes a Map operand and the
        comparison fails with ValidationException (the live dev failure of 2 Dec 2026,
        store.py try_spend_tokens). The headroom is computed here, in Python, because a
        ConditionExpression holds no arithmetic.
        """
        from botocore.exceptions import ClientError

        headroom = cap - amount
        try:
            self._table.update_item(
                Key={"pk": "BUDGET#bedrock", "sk": f"DAY#{day}"},
                UpdateExpression="SET #ttl = :ttl ADD #used :est",
                ConditionExpression="attribute_not_exists(#used) OR #used <= :headroom",
                ExpressionAttributeNames={"#ttl": "ttl", "#used": "tokens"},
                ExpressionAttributeValues={
                    ":est": int(amount),
                    ":headroom": int(headroom),
                    ":ttl": int(self._clock() + BUDGET_TTL_SECONDS),
                },
            )
        except ClientError as exc:
            if exc.response.get("Error", {}).get("Code") == "ConditionalCheckFailedException":
                return False
            raise
        return True

    def adjust_tokens(self, day: str, delta: int) -> None:
        """Settle the counter after a call: add ``actual - estimate`` (never below zero).

        Read-then-set, both with plain values; a concurrent writer can only make the
        counter larger, never negative."""
        item = self._live(
            self._table.get_item(Key={"pk": "BUDGET#bedrock", "sk": f"DAY#{day}"}).get("Item")
        )
        current = int(item.get("tokens", 0)) if item else 0
        self._table.update_item(
            Key={"pk": "BUDGET#bedrock", "sk": f"DAY#{day}"},
            UpdateExpression="SET #used = :total",
            ExpressionAttributeNames={"#used": "tokens"},
            ExpressionAttributeValues={":total": int(max(0, current + delta))},
        )
