"""The rite items and the pull-request counters (design 7.2, 7.3). The boto3 table resource is
passed in.

``RITE#<riteId>`` sits under the scan, so ownership follows from the unguessable scan id.
``RL#<key>`` holds a counter per hour;
the conditional write makes the limit check atomic.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from typing import Any, Final, Protocol

from scan.store import Doc

RITE_TTL_SECONDS: Final = 30 * 24 * 3600
WINDOW_TTL_SECONDS: Final = 2 * 3600
UPDATABLE: Final = frozenset({"status", "prUrl", "prNumber", "branch", "error", "updatedAt"})


class RiteTable(Protocol):
    def put_rite(self, scan_id: str, rite_id: str, item: dict[str, Any]) -> bool: ...
    def get_rite(self, scan_id: str, rite_id: str) -> Doc | None: ...
    def update_rite(self, scan_id: str, rite_id: str, **attrs: Any) -> None: ...
    def hit(self, key: str, window: str, limit: int) -> bool: ...


class DynamoRiteTable:
    def __init__(
        self, resource: Any, table_name: str, clock: Callable[[], int] | None = None
    ) -> None:
        self._table = resource.Table(table_name)
        self._clock = clock or (lambda: int(time.time()))

    def put_rite(self, scan_id: str, rite_id: str, item: dict[str, Any]) -> bool:
        """Store or replace a rite unless its pull request is already open. False when it is open
        (nothing written).
        """
        try:
            self._table.put_item(
                Item={
                    **item,
                    "pk": f"SCAN#{scan_id}",
                    "sk": f"RITE#{rite_id}",
                    "ttl": self._clock() + RITE_TTL_SECONDS,
                },
                ConditionExpression="attribute_not_exists(pk) OR #s <> :open",
                ExpressionAttributeNames={"#s": "status"},
                ExpressionAttributeValues={":open": "PR_OPEN"},
            )
        except self._table.meta.client.exceptions.ConditionalCheckFailedException:
            return False
        return True

    def get_rite(self, scan_id: str, rite_id: str) -> Doc | None:
        item = self._table.get_item(Key={"pk": f"SCAN#{scan_id}", "sk": f"RITE#{rite_id}"}).get(
            "Item"
        )
        if item is None or int(item.get("ttl", 0)) < self._clock():
            return None
        return dict(item)

    def update_rite(self, scan_id: str, rite_id: str, **attrs: Any) -> None:
        if not attrs or set(attrs) - UPDATABLE:
            raise ValueError("unsupported rite attributes")
        names = {f"#a{i}": k for i, k in enumerate(attrs)}
        values = {f":v{i}": v for i, v in enumerate(attrs.values())}
        self._table.update_item(
            Key={"pk": f"SCAN#{scan_id}", "sk": f"RITE#{rite_id}"},
            UpdateExpression="SET " + ", ".join(f"#a{i} = :v{i}" for i in range(len(attrs))),
            ExpressionAttributeNames=names,
            ExpressionAttributeValues=values,
            ConditionExpression="attribute_exists(pk)",
        )

    def hit(self, key: str, window: str, limit: int) -> bool:
        """Count one use in this hour's window. False when the limit is already reached (nothing is
        counted).
        """
        try:
            self._table.update_item(
                Key={"pk": f"RL#{key}", "sk": f"WINDOW#{window}"},
                UpdateExpression="ADD #c :one SET #t = :ttl",
                ConditionExpression="attribute_not_exists(#c) OR #c < :limit",
                ExpressionAttributeNames={"#c": "count", "#t": "ttl"},
                ExpressionAttributeValues={
                    ":one": 1,
                    ":limit": limit,
                    ":ttl": self._clock() + WINDOW_TTL_SECONDS,
                },
            )
        except self._table.meta.client.exceptions.ConditionalCheckFailedException:
            return False
        return True
