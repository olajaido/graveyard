"""The evidence payload (design 3.3): the allow-list, the derived numbers, the
canonical JSON and the cache key."""

from __future__ import annotations

from narrate import evidence
from narrate.tests.support import AS_OF, node


def test_payload_has_only_the_allow_listed_keys() -> None:
    payload = evidence.build_payload(node(), AS_OF)
    assert set(payload) == {
        "name",
        "ecosystem",
        "version",
        "purl",
        "state",
        "cursed",
        "wounded",
        "deadReason",
        "mortality",
        "confidence",
        "signals",
        "derived",
        "untrusted",
    }


def test_derived_numbers_come_from_the_dates() -> None:
    payload = evidence.build_payload(node(), AS_OF)
    assert payload["derived"]["years_since_last_release"] == 8  # 2018-02-01 to 2026-11-13
    assert payload["derived"]["months_since_last_push"] == 91  # 2019-04-02 to 2026-11-13


def test_derived_never_negative_for_future_dates() -> None:
    payload = evidence.build_payload(
        node(
            signals={
                "s2_latest_release_at": "2030-01-01",
                "s3_last_push_at": "2031-06-01",
            }
        ),
        AS_OF,
    )
    assert payload["derived"]["years_since_last_release"] == 0
    assert payload["derived"]["months_since_last_push"] == 0


def test_untrusted_strings_are_cleaned_and_cut() -> None:
    payload = evidence.build_payload(node(repo="a\u202eb" + "x" * 400), AS_OF)
    assert all(len(s) <= 200 for s in payload["untrusted"])
    assert all("\u202e" not in s for s in payload["untrusted"])


def test_advisory_ids_not_summaries() -> None:
    payload = evidence.build_payload(node(), AS_OF)
    assert payload["signals"]["s7_advisories"] == ["GHSA-xxxx"]


def test_canonical_is_deterministic_and_sorted() -> None:
    payload = evidence.build_payload(node(), AS_OF)
    once = evidence.canonical(payload)
    keys_swapped = {k: payload[k] for k in reversed(list(payload))}
    assert once == evidence.canonical(keys_swapped)
    assert once == evidence.canonical(evidence.build_payload(node(), AS_OF))


def test_key_changes_with_payload_model_or_prompt_version() -> None:
    payload = evidence.build_payload(node(), AS_OF)
    base = evidence.evidence_key(payload, "n1", "eu.anthropic.claude-haiku-5-5")
    assert base == evidence.evidence_key(payload, "n1", "eu.anthropic.claude-haiku-5-5")
    other = evidence.evidence_key(
        evidence.build_payload(node(mortality=99), AS_OF), "n1", "eu.anthropic.claude-haiku-5-5"
    )
    assert base != other or node().get("mortality") == 99
    assert base != evidence.evidence_key(payload, "n2", "eu.anthropic.claude-haiku-5-5")
    assert base != evidence.evidence_key(payload, "n1", "eu.anthropic.claude-sonnet-5-5")


def test_allowed_numbers_includes_the_derived_years() -> None:
    payload = evidence.build_payload(node(), AS_OF)
    assert 8 in evidence.allowed_numbers(payload)
    assert 91 in evidence.allowed_numbers(payload)
