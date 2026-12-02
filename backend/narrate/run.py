"""The narrate orchestration for one scan (WP1-NAR-1 to WP1-NAR-10, design 3.5, 3.6).

Select the Dead, Ailing and Cursed graves in priority order; for each: cache lookup,
budget, guardrail, one Converse call, validation, storage. Anything that fails gives
the deterministic template, and a scan never fails because narration failed (AU-4,
WP1-NAR-6). No evidence text and no model output is ever logged (WP1-NAR-9).
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Final

from core.scan.ids import is_scan_id
from narrate import bedrock, budget, evidence, prompt, template, validate
from scan.config import flag_on, kill_switch_on
from scan.store import NARRATION_TTL_SECONDS, NarrateStore

log = logging.getLogger("graveyard")

GRAVE_STATES: Final = ("dead", "ailing")
type Getter = Callable[[str], str]


@dataclass
class NarrateDeps:
    table: NarrateStore
    param: Getter
    metric: Callable[..., None]  # metric(name, value, unit="Count", **dimensions)
    now: Callable[[], float]
    bedrock: Callable[[], bedrock.BedrockClient]  # built once, only when a call is due
    guardrail_id: str
    guardrail_version: str
    nonce: Callable[[], str] = prompt.new_nonce


def _day(now: float) -> str:
    return datetime.fromtimestamp(now, UTC).strftime("%Y%m%d")


def _select(nodes: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Dead, Ailing and Cursed graves, priority first (WP1-NAR-1, WP1-NAR-7)."""

    def grave(node: dict[str, Any]) -> bool:
        return node.get("state") in GRAVE_STATES or bool(node.get("cursed"))

    def order(node: dict[str, Any]) -> tuple[float, str]:
        priority = node.get("priority")
        return (-(priority if isinstance(priority, (int, float)) else 0.0), str(node["purl"]))

    return sorted((n for n in nodes if grave(n)), key=order)


def _write(
    deps: NarrateDeps,
    scan_id: str,
    node: dict[str, Any],
    text: str,
    source: str,
    key: str | None,
    model: str,
) -> None:
    deps.table.set_narrative(scan_id, str(node["purl"]), text, source, evidence.NARRATIVE_VERSION)
    if key is not None:
        deps.table.put_narration(
            str(node["purl"]),
            key,
            {
                "text": text,
                "source": source,
                "model": model,
                "promptVersion": prompt.PROMPT_VERSION,
            },
            NARRATION_TTL_SECONDS,
        )


def _fallback(
    deps: NarrateDeps,
    scan_id: str,
    node: dict[str, Any],
    payload: evidence.Payload,
    reason: str,
) -> None:
    _write(deps, scan_id, node, template.narrative(payload), "template", None, "")
    deps.metric("NarrateFallback", 1, reason=reason)


def _caps(deps: NarrateDeps) -> tuple[str, int, int]:
    """The model ID and the two caps from SSM. Any read failure disables the calls."""
    try:
        model = deps.param("bedrock/narrate-model")
        scan_cap = int(deps.param("bedrock/scan-token-cap"))
        daily_cap = int(deps.param("bedrock/daily-token-cap"))
    except Exception:
        return "", 0, 0
    if not model.startswith("eu.") or model.startswith("global."):  # WP1-NAR-2
        return "", 0, 0
    return model, max(0, scan_cap), max(0, daily_cap)


def run(event: dict[str, Any], deps: NarrateDeps) -> dict[str, Any]:
    """Narrate one scan. Returns counts; never raises for a narration problem."""
    scan_id = event.get("scanId")
    if not isinstance(scan_id, str) or not is_scan_id(scan_id):
        return {"skipped": True, "reason": "input"}
    if not flag_on(deps.param, "narrate"):
        return {"skipped": True, "reason": "flag"}  # WP1-NAR-10: the step does nothing
    try:
        paused = kill_switch_on(deps.param)
    except Exception:  # an unreadable switch means paused (fail closed)
        paused = True

    nodes = deps.table.list_nodes(scan_id)
    selected = _select(nodes)
    if not selected:
        return {"narrated": 0, "fallback": 0}

    today = datetime.fromtimestamp(deps.now(), UTC).strftime("%Y-%m-%d")
    payloads: dict[str, evidence.Payload] = {}
    names: list[str] = []
    for node in selected:
        payload = evidence.build_payload(node, str(node.get("asOf") or today))
        payloads[str(node["purl"])] = payload
        names.append(evidence.package_name(payload))

    model, scan_cap, daily_cap = _caps(deps)
    scan_budget = budget.ScanBudget(scan_cap)
    day = _day(deps.now())
    day_capped = False

    narrated = 0
    fallbacks = 0
    for node in selected:
        purl = str(node["purl"])
        payload = payloads[purl]
        key = evidence.evidence_key(payload, prompt.PROMPT_VERSION, model) if model else ""
        cached = deps.table.get_narration(purl, key) if key else None
        if cached is not None and cached.get("text"):
            # WP1-NAR-8: the same grave never pays twice.
            _write(deps, scan_id, node, str(cached["text"]), "model", None, model)
            deps.metric("NarrateCacheHit", 1)
            narrated += 1
            continue
        if paused or not model:
            _fallback(deps, scan_id, node, payload, "kill-switch" if paused else "disabled")
            fallbacks += 1
            continue
        nonce = deps.nonce()
        block = prompt.user_block(payload, nonce)
        if block is None:
            _fallback(deps, scan_id, node, payload, "oversize")
            fallbacks += 1
            continue
        est = budget.estimate(block)
        # Order (T4.3 fix): input guardrail, caps, model, output guardrail, validate, store.
        # A blocked input never reaches the model (D-P1-2), and no token is reserved for it.
        verdict = bedrock.apply_guardrail(
            deps.bedrock(), deps.guardrail_id, deps.guardrail_version, block, "INPUT"
        )
        if verdict:
            if verdict == bedrock.GUARDRAIL_BLOCKED:
                deps.metric("NarrateGuardrailBlocked", 1, stage="input")  # WP1-NAR-4
            _fallback(deps, scan_id, node, payload, verdict)
            fallbacks += 1
            continue
        # Both caps are enforced BEFORE the model call (WP1-NAR-7).
        if not scan_budget.try_spend(est) or day_capped:
            _fallback(deps, scan_id, node, payload, "cap")
            fallbacks += 1
            continue
        if not deps.table.try_spend_tokens(day, est, daily_cap):
            day_capped = True  # the day is spent: the rest of the scan gets templates
            scan_budget.refund(est)
            _fallback(deps, scan_id, node, payload, "cap")
            fallbacks += 1
            continue
        result = bedrock.converse(deps.bedrock(), model, prompt.SYSTEM, block)
        if result.reason is not None:
            deps.table.adjust_tokens(day, -est)
            scan_budget.refund(est)
            _fallback(deps, scan_id, node, payload, result.reason)
            fallbacks += 1
            continue
        # The model output is filtered by the same guardrail (output side, design 3.8)
        # before any validator runs and before anything is stored (T4.3 fix).
        output_verdict = bedrock.apply_guardrail(
            deps.bedrock(), deps.guardrail_id, deps.guardrail_version, result.text, "OUTPUT"
        )
        if output_verdict:
            deps.table.adjust_tokens(day, result.tokens - est)
            if output_verdict == bedrock.GUARDRAIL_BLOCKED:
                deps.metric("NarrateGuardrailBlocked", 1, stage="output")
                reason = output_verdict
            else:
                reason = bedrock.GUARDRAIL_ERROR
            _fallback(deps, scan_id, node, payload, reason)
            fallbacks += 1
            continue
        rejected = validate.reason(result.text, payload, names, nonce)
        deps.table.adjust_tokens(day, result.tokens - est)
        if rejected is not None:
            _fallback(deps, scan_id, node, payload, rejected)
            fallbacks += 1
            continue
        _write(deps, scan_id, node, result.text, "model", key, model)
        deps.metric("BedrockTokens", result.tokens or est, "Count")
        narrated += 1
    return {"narrated": narrated, "fallback": fallbacks}
