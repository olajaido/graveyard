"""The one verdict entry point: every Graveyard surface classifies a package here.

The hosted workflow (``workflow.classify``), the CLI (``graveyard autopsy``,
``graveyard check-install``), the MCP server and the Power's install-blocker hook all call
``classify_package`` or ``classify_all``. They run mortality model v2 and nothing else, so
the same signals give the same state, dead reason, overlays, mortality, confidence and
priority on every surface. Pure: no I/O, no clock (``as_of`` is inside ``Signals``).

Dead means declared (PRD amendment v1.4): the score alone never makes a package Dead.

``install_action`` is the install policy shared by the CLI, MCP and the hook: BLOCK on Dead or
Cursed, WARN on Ailing or Wounded, never block on a score alone.

Model v1 stays in ``core.scoring`` only, for the closed evaluation (``backend/eval``).
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any, Final, Literal

from core.scoring import sort_results
from core.scoring.types import BaseState, ScoringResult, Signals, Weights
from core.scoring.v2 import score_package_v2

__all__ = [
    "InstallAction",
    "Verdict",
    "api_fields",
    "classify_all",
    "classify_package",
    "evidence_key",
    "install_action",
]

type InstallAction = Literal["block", "warn", "allow"]

# The scored risk each contribution id stands for: the evidence key that backs it.
_RISK_EVIDENCE: Final = {
    "r2": "s2_latest_release_at",
    "r3": "s3_last_push_at",
    "r4": "s4_maintained",
    "r5": "s5_committers",
    "r6": "s6_open_issues",
    "r8": "s8_overall",
}


def api_fields(scoring: ScoringResult) -> dict[str, Any]:
    """The verdict fields the scan API exposes on a node (SB-CLS-3), camelCase.

    ``state`` is the lowercase base state; ``priority`` is derived from ``mortality``,
    ``exposure`` and ``cursed`` (the priority inputs are returned beside it).
    """
    return {
        "state": scoring.base_state.value.lower(),
        "deadReason": scoring.dead_reason,
        "cursed": scoring.cursed,
        "wounded": scoring.wounded,
        "mortality": scoring.mortality,
        "confidence": scoring.confidence,
        "priority": scoring.priority,
        "exposure": scoring.exposure,
        "exposureAssumed": scoring.exposure_assumed,
        "servicesAffected": scoring.services_affected,
        "modelVersion": scoring.model_version,
    }


def install_action(scoring: ScoringResult) -> InstallAction:
    """The install policy: block Dead (declared) or Cursed, warn Ailing or Wounded, else allow.

    A package is never blocked on its score alone. Under model v2 Dead already means declared;
    the explicit ``dead_reason`` test keeps that true if a result from another model arrives.
    """
    if scoring.cursed or (
        scoring.base_state is BaseState.DEAD and scoring.dead_reason == "declared"
    ):
        return "block"
    if scoring.base_state is BaseState.AILING or scoring.wounded:
        return "warn"
    return "allow"


def evidence_key(scoring: ScoringResult, signals: Signals) -> str | None:
    """The evidence key whose ``source_url`` the API shows for this verdict, or ``None``.

    Declared Dead: ``s1_declared_death``. Cursed or Wounded: ``s7_advisories`` (or
    ``s1b_version_deprecated`` when only the version deprecation wounds). Ailing: the evidence
    of the largest scored contribution (ties break by risk id).
    """
    if scoring.dead_reason == "declared":
        return "s1_declared_death"
    if scoring.cursed or (scoring.wounded and signals.s7_advisories):
        return "s7_advisories"
    if scoring.wounded and signals.s1b_version_deprecated:
        return "s1b_version_deprecated"
    if scoring.base_state in (BaseState.AILING, BaseState.DEAD):
        present = [(rid, v) for rid, v in scoring.contributions.items() if v is not None]
        present.sort(key=lambda item: (-item[1], item[0]))
        for rid, _value in present:
            key = _RISK_EVIDENCE.get(rid)
            if key is not None:
                return key
    return None


@dataclass(frozen=True)
class Verdict:
    """The verdict on one package version, with the full scoring result behind it."""

    scoring: ScoringResult

    @property
    def purl(self) -> str:
        return self.scoring.purl

    @property
    def action(self) -> InstallAction:
        return install_action(self.scoring)

    def api_fields(self) -> dict[str, Any]:
        return api_fields(self.scoring)


def classify_package(signals: Signals, weights: Weights | None = None) -> Verdict:
    """Classify one package version under model v2. Pure and deterministic."""
    return Verdict(score_package_v2(signals, weights))


def classify_all(signals: Iterable[Signals]) -> tuple[Verdict, ...]:
    """Classify every package and return the verdicts in priority order (``sort_results``)."""
    ordered = sort_results([classify_package(s).scoring for s in signals])
    return tuple(Verdict(scoring) for scoring in ordered)
