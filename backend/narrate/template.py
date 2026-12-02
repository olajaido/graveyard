"""The deterministic fallback (WP1-NAR-6). A pure function of the payload: the state,
the dead reason and the dated facts only. No string from a third party appears in it,
so a poisoned evidence payload cannot reach the certificate through the fallback.
The template is also the kill-switch and capped-everywhere text."""

from __future__ import annotations

from narrate.evidence import Payload


def _dated(payload: Payload) -> str:
    derived = payload.get("derived") or {}
    years = derived.get("years_since_last_release")
    months = derived.get("months_since_last_push")
    facts: list[str] = []
    if isinstance(years, int) and years > 0:
        facts.append(
            f"its last release was {years} year{'s' if years != 1 else ''} before this scan"
        )
    if isinstance(months, int) and months > 0:
        facts.append(
            f"its repository last saw a push {months} month{'s' if months != 1 else ''} ago"
        )
    if not facts:
        return ""
    return " " + " and ".join(facts).strip().rstrip(".") + "."


def narrative(payload: Payload) -> str:
    """The fallback text. Two sentences at most, no third-party string."""
    state = str(payload.get("state") or "")
    if payload.get("cursed"):
        first = "Cursed: a known vulnerability affects this version and no fixed version exists."
        second = "Upgrade is not the answer here; the maintainers or a replacement are."
        return f"{first} {second}"
    if state == "dead":
        if payload.get("deadReason") == "score":
            first = (
                "Pronounced dead on its abandonment score: the maintenance signals faded together."
            )
        else:
            first = "Declared dead: its source reports it as deprecated, archived or retired."
        return (first + _dated(payload)).strip()
    if state == "ailing":
        first = "Ailing: its maintenance signals are declining, but it is not declared dead."
        return (first + _dated(payload)).strip()
    if state == "resting":
        first = "Resting: quiet, with no risk indicators. Finished, not abandoned."
        return first
    return "No verdict was recorded for this package."
