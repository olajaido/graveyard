"""The budget (design 3.5): the estimate, the per-scan cap, the conditional daily
counter and the never-negative adjustment."""

from __future__ import annotations

import pytest
from hypothesis import given
from hypothesis import strategies as st

from narrate import budget
from scan.fakes import FakeTable


def test_estimate_covers_block_system_and_output() -> None:
    assert budget.estimate("") == budget.SYSTEM_TOKENS + budget.OUTPUT_TOKENS
    assert budget.estimate("x" * 300) == 100 + 360


def test_scan_budget_enforces_the_cap() -> None:
    cap = budget.ScanBudget(500)
    assert cap.try_spend(400)
    assert not cap.try_spend(200)
    assert cap.spent == 400
    cap.refund(400)
    assert cap.spent == 0
    assert cap.try_spend(200)


def test_daily_counter_is_atomic_and_capped() -> None:
    table = FakeTable()
    assert table.try_spend_tokens("20261129", 300, 1000)
    assert table.try_spend_tokens("20261129", 700, 1000)
    assert not table.try_spend_tokens("20261129", 1, 1000)
    assert table.tokens["20261129"] == 1000


def test_adjust_never_goes_negative() -> None:
    table = FakeTable()
    table.try_spend_tokens("20261129", 300, 1000)
    table.adjust_tokens("20261129", -500)
    assert table.tokens["20261129"] == 0
    table.adjust_tokens("20261129", 50)
    assert table.tokens["20261129"] == 50


def test_days_are_independent() -> None:
    table = FakeTable()
    table.try_spend_tokens("20261129", 1000, 1000)
    assert table.try_spend_tokens("20261130", 1000, 1000)


@pytest.mark.property
@given(st.lists(st.integers(1, 100), max_size=50), st.integers(1, 200))
def test_scan_budget_never_overspends(spends: list[int], cap: int) -> None:
    purse = budget.ScanBudget(cap)
    spent = 0
    for amount in spends:
        if purse.try_spend(amount):
            spent += amount
    assert spent <= cap
