"""Token budgeting (WP1-NAR-7, design 3.5).

The estimate is checked against the per-scan cap and, through an atomic conditional
write, against the per-day counter *before* every call. After the call the counter is
adjusted by ``actual - estimate`` (the counter never goes below zero).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

SYSTEM_TOKENS = 160
OUTPUT_TOKENS = 200


def estimate(block: str) -> int:
    """The estimated token cost of one call (design 3.5)."""
    return -(-len(block) // 3) + SYSTEM_TOKENS + OUTPUT_TOKENS


@dataclass
class ScanBudget:
    """The per-scan cap, in memory: one narrate invocation, one scan."""

    cap: int
    _spent: int = 0

    def try_spend(self, amount: int) -> bool:
        if self._spent + amount > self.cap:
            return False
        self._spent += amount
        return True

    def refund(self, amount: int) -> None:
        """Give back an estimate that was reserved but not used."""
        self._spent = max(0, self._spent - amount)

    @property
    def spent(self) -> int:
        return self._spent


class DailyBudget(Protocol):
    """The per-day counter in DynamoDB (``BUDGET#bedrock`` / ``DAY#<yyyymmdd>``)."""

    def try_spend(self, day: str, amount: int, cap: int) -> bool: ...

    def adjust(self, day: str, delta: int) -> None: ...
