"""The pull request text (Appendix B, pr-voice.md): sober, factual, no theme, no third-party text.

Every dynamic value is either our own constant, a validated name, or passes ``clean``. A package
name that is not a plain
registry name is refused rather than escaped.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from typing import Any, Final

from core.scan.links import evidence_links
from rites.errors import RiteError
from rites.plan import Plan

_NAME: Final = re.compile(r"(@[a-z0-9][a-z0-9._-]*/)?[A-Za-z0-9][A-Za-z0-9._-]*")
_VERSION: Final = re.compile(r"[A-Za-z0-9][A-Za-z0-9._+!-]{0,63}")
_REASON: Final = re.compile(r"[A-Za-z0-9 _:,.-]{1,60}")


def clean(text: str) -> str:
    """Make a short value inert in Markdown: no backtick, bracket, angle bracket, mention,
    newline.
    """
    return re.sub(r"[`<>\[\]()@\r\n]", "", text)[:200]


def slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:30] or "package"


def branch_name(plan: Plan) -> str:
    return f"graveyard/reincarnate/{slug(plan.package)}-{plan.rite_id[:8]}"


def title(plan: Plan) -> str:
    return f"Remove {plan.package}: {clean(plan.alternative.replacement)}"[:120]


def commit_message(plan: Plan) -> str:
    note = (
        f"Draft by Graveyard (mortality model {plan.model_version}). "
        "See the pull request for the evidence."
    )
    return f"Remove {plan.package}\n\n{note}"


def cause(node: Mapping[str, Any]) -> str:
    state = str(node.get("state") or "unknown")
    reason = node.get("deadReason")
    base = f"Graveyard's model rates it {clean(state)}"
    if isinstance(reason, str) and _REASON.fullmatch(reason):
        base += f" ({clean(reason)})"
    return base


def evidence(node: Mapping[str, Any]) -> list[str]:
    signals = node.get("signals")
    advisories = signals.get("s7_advisories") if isinstance(signals, Mapping) else None
    ids = (
        [a["id"] for a in advisories if isinstance(a, Mapping) and isinstance(a.get("id"), str)]
        if isinstance(advisories, list)
        else []
    )
    links = evidence_links(
        str(node["purl"]), node.get("repo") if isinstance(node.get("repo"), str) else None, ids
    )
    return [
        f"- {clean(str(link.get('kind', 'link')))}: {link['url']}"
        for link in links
        if isinstance(link.get("url"), str)
    ]


def pr_body(plan: Plan, node: Mapping[str, Any]) -> str:
    if _NAME.fullmatch(plan.package) is None:
        raise RiteError("INVALID_INPUT")
    version = str(node["purl"]).rsplit("@", 1)[-1] if "@" in str(node["purl"]) else ""
    if version and _VERSION.fullmatch(version) is None:
        version = ""
    label = f"{plan.package}@{version}" if version else plan.package
    files = "\n".join(f"- `{e.path}`" for e in plan.edits)
    links = "\n".join(evidence(node)) or "- No evidence links were available."
    lock = {
        "edited": plan.lockfile_note,
        "instructions": plan.lockfile_note,
        "none": "This repository has no lockfile for the changed file.",
    }[plan.lockfile_mode]
    return (
        f"## Remove `{label}`\n\n"
        f"**Why:** `{plan.package}` is no longer maintained as a dependency worth keeping. "
        f"{cause(node)}. "
        f"{clean(plan.alternative.note)}\n\n"
        f"**Replacement:** {clean(plan.alternative.replacement)}.\n\n"
        f"**Evidence**\n{links}\n\n"
        f"**What changed**\n{files}\n\n"
        f"- {lock}\n"
        f"- No source file was changed: Graveyard searched {plan.searched} source file(s) in this "
        "repository and found no import of the package.\n\n"
        "**How to test**\n- Run your test suite and your build. "
        "Check any code outside this repository that may rely on the package.\n\n"
        "**Rollback**\nRevert this pull request; no data or schema changes.\n\n"
        f"_Draft opened by Graveyard (mortality model {plan.model_version}). "
        "Review before merging._\n"
    )
