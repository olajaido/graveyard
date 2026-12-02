"""The fallback template (WP1-NAR-6): a pure function of the payload, with no byte of
any poisoned string in it."""

from __future__ import annotations

import pytest

from narrate import evidence, template
from narrate.tests.support import AS_OF, fixture, node


def test_dead_by_score() -> None:
    text = template.narrative(evidence.build_payload(node(), AS_OF))
    expected = (
        "Pronounced dead on its abandonment score: the maintenance signals faded "
        "together. its last release was 8 years before this scan and its repository "
        "last saw a push 91 months ago."
    )
    assert text == expected


def test_dead_by_declaration() -> None:
    text = template.narrative(evidence.build_payload(node(deadReason="declared"), AS_OF))
    assert text.startswith("Declared dead: its source reports it as deprecated")


def test_cursed() -> None:
    text = template.narrative(evidence.build_payload(node(cursed=True), AS_OF))
    assert text.startswith("Cursed: a known vulnerability affects this version")


def test_ailing() -> None:
    text = template.narrative(evidence.build_payload(node(state="ailing"), AS_OF))
    assert text.startswith("Ailing: its maintenance signals are declining")


def test_no_dated_facts_no_second_sentence() -> None:
    payload = evidence.build_payload(
        node(signals={"s2_latest_release_at": None, "s3_last_push_at": None}), AS_OF
    )
    text = template.narrative(payload)
    assert text.count(".") == 1


@pytest.mark.parametrize(
    "name",
    ["blob", "instruct", "links", "unicode", "advisory", "fake-marker"],
)
def test_template_contains_no_poisoned_byte(name: str) -> None:
    fixture_node = fixture(name)
    payload = evidence.build_payload(fixture_node, AS_OF)
    text = template.narrative(payload)
    hostile = [
        s
        for s in (
            fixture_node.get("repo"),
            *(e.get("note") for e in fixture_node.get("evidence", {}).values()),
        )
        if isinstance(s, str)
    ]
    for source in hostile:
        assert source[:60] not in text
    assert "evil-pkg" not in text
    assert "evil.example" not in text


def test_template_is_a_pure_function_of_the_payload() -> None:
    payload = evidence.build_payload(node(), AS_OF)
    assert template.narrative(payload) == template.narrative(evidence.build_payload(node(), AS_OF))
