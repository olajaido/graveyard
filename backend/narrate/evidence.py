"""The evidence payload (design 3.3): the allow-listed facts of one node, plus the
derived numbers, plus the untrusted strings. The payload is the only input to the
model. Canonical JSON of it is the cache key half and the number set the validator
checks against.

Pure: no I/O, no environment. The node record is the stored ``NODE#`` document of
``core.scan.records.build_node_record``.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Mapping
from datetime import date
from typing import Any, Final

from core.purl import parse_purl
from narrate import sanitise

type Payload = dict[str, Any]

_DIGITS: Final = re.compile(r"\d+")

# The typed signals that may enter the payload: every value is a date, a number, a
# boolean or a list of advisory IDs. Never free text (WP1-NAR-3).
_TYPED_SIGNALS: Final = (
    "s2_latest_release_at",
    "s3_last_push_at",
    "s4_maintained",
    "s5_committers",
    "s6_open_issues",
    "s6_closed_issues",
    "s7_advisories",
    "s8_overall",
    "s9_weekly_downloads",
)
# Fixed-list values (enums), not untrusted.
_FIXED_LIST: Final = ("state", "deadReason", "ecosystem")

NARRATIVE_VERSION: Final = "n2"


def _name_and_ecosystem(purl: str) -> tuple[str, str, str]:
    parsed = parse_purl(purl)
    name = "/".join((parsed.namespace, parsed.name)) if parsed.namespace else parsed.name
    return name, parsed.ecosystem, parsed.version or ""


def _months_between(then: date, now: date) -> int:
    return (now.year - then.year) * 12 + (now.month - then.month)


def build_payload(node: Mapping[str, Any], scan_as_of: str) -> Payload:
    """One node's evidence payload. ``scan_as_of`` is the ISO date of the scan."""
    name, ecosystem, version = _name_and_ecosystem(str(node["purl"]))
    raw_signals = node.get("signals")
    signals: Mapping[str, Any] = raw_signals if isinstance(raw_signals, Mapping) else {}
    typed: dict[str, Any] = {}
    untrusted: list[str] = []
    for key in _TYPED_SIGNALS:
        if key not in signals or signals[key] is None:
            continue
        value = signals[key]
        if key == "s7_advisories" and isinstance(value, list):
            typed[key] = [str(a.get("id")) for a in value if isinstance(a, Mapping) and a.get("id")]
        else:
            typed[key] = value
    # The untrusted block: every free string of the record. The name, the repo and the
    # evidence notes are the strings a third party can influence, so they are cleaned
    # and truncated and they never leave the block (design 3.3).
    untrusted.append(sanitise.clean(name))
    repo = node.get("repo")
    if isinstance(repo, str):
        untrusted.append(sanitise.clean(repo))
    raw_evidence = node.get("evidence")
    evidence: Mapping[str, Any] = raw_evidence if isinstance(raw_evidence, Mapping) else {}
    for key in sorted(evidence):
        entry = evidence[key]
        if not isinstance(entry, Mapping):
            continue
        note = entry.get("note")
        if isinstance(note, str):
            untrusted.append(sanitise.clean(note))

    as_of = date.fromisoformat(scan_as_of[:10])
    derived: dict[str, int | None] = {
        "years_since_last_release": None,
        "months_since_last_push": None,
    }
    release = signals.get("s2_latest_release_at")
    if isinstance(release, str) and release:
        try:
            derived["years_since_last_release"] = (
                _months_between(date.fromisoformat(release[:10]), as_of) // 12
            )
        except ValueError:
            derived["years_since_last_release"] = None
    if isinstance(derived["years_since_last_release"], int):
        derived["years_since_last_release"] = max(0, derived["years_since_last_release"])
    push = signals.get("s3_last_push_at")
    if isinstance(push, str) and push:
        try:
            derived["months_since_last_push"] = _months_between(
                date.fromisoformat(push[:10]), as_of
            )
        except ValueError:
            derived["months_since_last_push"] = None
    if isinstance(derived["months_since_last_push"], int):
        derived["months_since_last_push"] = max(0, derived["months_since_last_push"])

    payload: Payload = {
        "name": name,
        "ecosystem": ecosystem,
        "version": version,
        "purl": str(node["purl"]),
        "state": node.get("state"),
        "cursed": bool(node.get("cursed")),
        "wounded": bool(node.get("wounded")),
        "deadReason": node.get("deadReason"),
        "mortality": node.get("mortality"),
        "confidence": node.get("confidence"),
        "signals": typed,
        "derived": derived,
        "untrusted": [s for s in untrusted if s],
    }
    for key in _FIXED_LIST:
        if payload[key] is None:
            payload[key] = ""
    return payload


def canonical(payload: Payload) -> str:
    """Sorted keys, no spaces: the same payload always gives the same bytes."""
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def evidence_key(payload: Payload, prompt_version: str, model_id: str) -> str:
    """The cache key: a hash of (payload, prompt version, model ID) (WP1-NAR-8)."""
    digest = hashlib.sha256(
        (canonical(payload) + "\n" + prompt_version + "\n" + model_id).encode()
    ).hexdigest()
    return digest[:32]


def allowed_numbers(payload: Payload) -> set[int]:
    """Every integer the output may name: every digit run of the canonical payload."""
    text = canonical(payload)
    return {int(run) for run in _DIGITS.findall(text) if run}


def package_name(payload: Payload) -> str:
    return str(payload["name"])
