"""``core.verdict``: the shared entry point, the API fields and the install policy."""

from __future__ import annotations

from dataclasses import replace
from datetime import date

import pytest
from hypothesis import given
from hypothesis import strategies as st

from core.scoring import score_package
from core.scoring.types import Advisory, BaseState, Signals
from core.verdict import api_fields, classify_all, classify_package, evidence_key, install_action

AS_OF = date(2026, 11, 3)
STALE = Signals(
    purl="pkg:npm/stale@1.0.0",
    as_of=AS_OF,
    s2_latest_release_at=date(2015, 1, 1),
    s3_last_push_at=date(2015, 1, 1),
    s4_maintained=0.0,
    s5_committers=1,
    s6_open_issues=90,
    s6_closed_issues=10,
    s8_overall=1.0,
    s7_advisories=(),
    s9_weekly_downloads=5,
)
API_KEYS = {
    "state", "deadReason", "cursed", "wounded", "mortality", "confidence", "priority",
    "exposure", "exposureAssumed", "servicesAffected", "modelVersion",
}  # fmt: skip


def test_a_high_score_alone_is_ailing_not_dead_where_v1_said_dead() -> None:
    assert score_package(STALE).base_state is BaseState.DEAD  # v1, for the contrast only
    scoring = classify_package(STALE).scoring
    assert (scoring.base_state, scoring.dead_reason, scoring.model_version) == (
        BaseState.AILING,
        None,
        "v2",
    )
    assert install_action(scoring) == "warn"


def test_a_declaration_is_dead_and_blocks() -> None:
    verdict = classify_package(replace(STALE, s1_declared_death=True))
    assert verdict.scoring.dead_reason == "declared" and verdict.action == "block"
    assert evidence_key(verdict.scoring, STALE) == "s1_declared_death"


def test_cursed_blocks_and_wounded_warns() -> None:
    cursed = classify_package(
        replace(STALE, s7_advisories=(Advisory("A", False, date(2020, 1, 1)),))
    ).scoring
    assert cursed.cursed and install_action(cursed) == "block"
    fixable = replace(STALE, s2_latest_release_at=AS_OF, s3_last_push_at=AS_OF, s4_maintained=10.0,
                      s5_committers=9, s6_open_issues=0, s6_closed_issues=10, s8_overall=10.0,
                      s7_advisories=(Advisory("B", True, date(2020, 1, 1)),))  # fmt: skip
    wounded = classify_package(fixable).scoring
    assert wounded.wounded and not wounded.cursed and install_action(wounded) == "warn"
    assert evidence_key(wounded, fixable) == "s7_advisories"


def test_api_fields_have_the_names_the_api_uses() -> None:
    fields = classify_package(STALE).api_fields()
    assert set(fields) == API_KEYS
    assert fields["state"] == "ailing" and fields == api_fields(classify_package(STALE).scoring)


def test_classify_all_is_in_priority_order() -> None:
    other = replace(STALE, purl="pkg:npm/other@1.0.0", s1_declared_death=True)
    verdicts = classify_all([STALE, other])
    priorities = [v.scoring.priority or 0.0 for v in verdicts]
    assert priorities == sorted(priorities, reverse=True)


@pytest.mark.property
@given(
    st.dates(min_value=date(2000, 1, 1), max_value=AS_OF),
    st.one_of(st.none(), st.booleans()),
    st.one_of(st.none(), st.floats(0, 10)),
)
def test_the_score_alone_never_blocks(
    release: date, declared: bool | None, maintained: float | None
) -> None:
    signals = replace(
        STALE,
        s2_latest_release_at=release,
        s1_declared_death=declared,
        s4_maintained=maintained,
        s7_advisories=(),
    )
    scoring = classify_package(signals).scoring
    assert scoring.dead_reason in (None, "declared")
    assert (install_action(scoring) == "block") is (declared is True)
