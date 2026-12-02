"""The sanitise property (WP1-NAR-3, T3.1): cleaned text has no control or format
character, is cut to 200 and never contains the nonce or the delimiter text."""

from __future__ import annotations

import pytest
from hypothesis import given
from hypothesis import strategies as st

from narrate import sanitise


def _any_text() -> st.SearchStrategy[str]:
    return st.text(max_size=600)


@given(_any_text())
@pytest.mark.property
def test_clean_has_no_control_or_format_characters(text: str) -> None:
    out = sanitise.clean(text)
    assert sanitise.is_clean(out)
    assert len(out) <= 200


@given(_any_text())
@pytest.mark.property
def test_clean_cuts_to_the_limit(text: str) -> None:
    assert len(sanitise.clean(text, limit=10)) <= 10


@given(_any_text())
@pytest.mark.property
def test_forbidden_never_survives(text: str) -> None:
    nonce = "0123456789abcdef"
    poisoned = f'{text}{nonce}{text}<evidence nonce="{nonce}">{nonce}'
    out = sanitise.remove_forbidden(
        sanitise.clean(poisoned),
        (nonce, "<evidence", "</evidence", "evidence nonce="),
    )
    assert nonce not in out
    assert "<evidence" not in out
    assert "</evidence" not in out
    assert sanitise.is_clean(out)


def test_clean_removes_bidi_and_tag_characters() -> None:
    hostile = "abc\u202edef\u2066ghi\u2029jkl" + "tag: \U000e0001\U000e0043"
    out = sanitise.clean(hostile)
    assert out == "abcdefghijkl" + "tag: "


def test_remove_forbidden_removes_every_occurrence() -> None:
    assert sanitise.remove_forbidden("axbxc", ("x",)) == "abc"
    assert sanitise.remove_forbidden("abc", ("",)) == "abc"
