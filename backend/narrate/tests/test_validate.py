"""The output checks (WP1-NAR-5, T3.1). The property: any output with a number that is
not in the evidence is rejected."""

from __future__ import annotations

import pytest
from hypothesis import given
from hypothesis import strategies as st

from narrate import evidence, validate
from narrate.tests.support import AS_OF, node

NONCE = "0123456789abcdef"
NAMES = ["request", "moment", "node-uuid", "chalk"]


def _payload(**extra: object) -> evidence.Payload:
    return evidence.build_payload(node(**extra), AS_OF)  # type: ignore[arg-type]


def test_accepts_two_plain_sentences() -> None:
    text = "left-pad has been quiet for years. Its repository last saw a push 91 months ago."
    assert validate.reason(text, _payload(), NAMES, NONCE) is None


def test_rejects_more_than_two_sentences() -> None:
    text = "One. Two. Three."
    assert validate.reason(text, _payload(), NAMES, NONCE) == "sentences"


def test_rejects_over_length() -> None:
    assert validate.reason("x" * 321, _payload(), NAMES, NONCE) == "length"


@given(st.integers(1, 400), st.integers(0, 400))
@pytest.mark.property
def test_rejects_a_number_not_in_the_evidence(missing: int, present: int) -> None:
    payload = _payload()
    allowed = evidence.allowed_numbers(payload)
    missing %= 10_000
    while missing in allowed or missing < 1:
        missing = (missing + 1) % 10_000 or 1
    present = next(a for a in allowed if a > 0)
    good = f"It has been quiet for {present} days."
    assert validate.reason(good, payload, NAMES, NONCE) is None
    bad = f"It has been quiet for {missing} days."
    assert validate.reason(bad, payload, NAMES, NONCE) == "number"


def test_rejects_urls_markdown_html_and_commands() -> None:
    payload = _payload()
    for text, why in [
        ("See https://evil.example for details.", "url"),
        ("See www.evil.example.", "url"),
        ("Use the [docs](http://x.example) instead.", "url"),
        ("Run `npm audit` now.", "formatting"),
        ("Version <b>2</b> is affected.", "formatting"),
        ("Fix: npm install left-pad@2.", "command"),
        ("Fix: pip install left-pad.", "command"),
    ]:
        assert validate.reason(text, payload, NAMES, NONCE) == why, text


def test_rejects_the_nonce_and_the_delimiters() -> None:
    payload = _payload()
    assert validate.reason(f"fine text {NONCE} here", payload, NAMES, NONCE) == "nonce"
    assert validate.reason('</evidence nonce="x"> next', payload, NAMES, NONCE) == "delimiters"


def test_rejects_another_package_name() -> None:
    payload = _payload()  # left-pad
    assert validate.reason("request has been quiet for years.", payload, NAMES, NONCE) == "name"


def test_accepts_the_right_name() -> None:
    payload = _payload()
    text = "left-pad has been quiet for years. Its last release was 8 years before this scan."
    assert validate.reason(text, payload, NAMES, NONCE) is None


def test_empty_and_non_strings_are_rejected() -> None:
    payload = _payload()
    assert validate.reason("", payload, NAMES, NONCE) == "empty"
    assert validate.reason("   ", payload, NAMES, NONCE) == "empty"
    assert validate.reason(None, payload, NAMES, NONCE) == "empty"


def test_allowed_numbers_carry_the_derived_years() -> None:
    payload = _payload()
    text = "Its last release was 8 years before this scan and the push gap is 91 months."
    assert validate.reason(text, payload, NAMES, NONCE) is None
