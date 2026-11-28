"""Verdict parity: every Graveyard surface gives the verdict the hosted product gives.

The surfaces are the workflow's classify step (hosted), the CLI (``graveyard autopsy``), the
MCP tool bodies (``autopsy_package`` and ``autopsy_project`` return ``finish(report_to_dict)``)
and the Power's install-blocker hook (``graveyard check-install``). Each is run on the same
packages and must give the same ``state``, ``deadReason``, ``cursed`` and ``wounded``, equal to
``core.verdict.classify_package`` and to a table written out by hand, so the comparison cannot
hold vacuously.

Two corpora:

* the nine recorded anchors, replayed from the cassette through every surface (the hook needs
  the network, so it can only see packages the cassette can answer);
* the haunted-house fixture (``design/fixtures/haunted-house`` and its copy in
  ``web/content``): ``lodash.template`` is the one grave whose signals are recorded in full, so
  it goes through the signals-based surfaces and the hook's outcome builder. The other graves
  hold only the hosted verdicts, which are checked against the model v2 invariant.

This file lives in ``mcp_server/tests`` because only that suite may import ``mcp_server``.

No network and no AWS: transports are the recorded cassette, tables are the in-memory fakes.
"""

from __future__ import annotations

import asyncio
import io
import json
from collections.abc import Mapping
from datetime import date
from pathlib import Path
from typing import Any

import pytest

from cli.app import run
from cli.args import parse_args
from cli.check_install import checked_from_row, evaluate
from cli.hook import Checked, blocks, warns
from cli.model import Report
from cli.pipeline import PURL_INPUTS, autopsy_requests, rank
from cli.report import report_to_dict
from cli.tests.support import FakeClock, make_env, single_repo_github, subset_replay_transport
from core.install import parse_install
from core.scan.records import result_from_json, result_to_json
from core.scoring.types import BaseState
from core.sources.model import SourceResult, SourceStats
from core.sources.secret import SecretToken
from core.sources.tests import recorded as rec
from core.verdict import classify_package, install_action
from mcp_server import tools
from mcp_server.tests.support import CLOCK_START
from workflow import classify
from workflow.tests.support import SCAN_ID, make_deps, queued_scan
from workflow.tests.test_autopsy_classify import seed_graph

REPO = Path(__file__).resolve().parents[3]
HAUNTED_DIRS = (
    REPO / "design" / "fixtures" / "haunted-house",
    REPO / "web" / "content" / "haunted-house",
)
AS_OF = rec.AS_OF
TOKEN = "parity-test-token-0123456789"

type Verdict4 = tuple[str, str | None, bool, bool]  # state, deadReason, cursed, wounded

# The nine recorded anchors under model v2, with a GitHub token and without one.
# v1 called pycrypto and nose "Dead by score"; v2 calls them Ailing. Without a token six has no
# GitHub signals: still Ailing (v1: Dead by score), and unverified for the gate.
EXPECTED: dict[bool, dict[str, Verdict4]] = {
    True: {
        "request": ("dead", "declared", True, False),
        "node-uuid": ("dead", "declared", False, False),
        "left-pad": ("dead", "declared", False, False),
        "express": ("alive", None, False, True),
        "uuid": ("alive", None, False, True),
        "moment": ("alive", None, False, True),
        "pycrypto": ("ailing", None, True, False),
        "nose": ("ailing", None, False, False),
        "six": ("resting", None, False, False),
    },
    False: {
        "request": ("dead", "declared", True, False),
        "node-uuid": ("dead", "declared", False, False),
        "left-pad": ("dead", "declared", False, False),
        "express": ("alive", None, False, True),
        "uuid": ("alive", None, False, True),
        "moment": ("alive", None, False, True),
        "pycrypto": ("ailing", None, True, False),
        "nose": ("ailing", None, False, False),
        "six": ("ailing", None, False, False),
    },
}


def _four(state: str, dead_reason: str | None, cursed: bool, wounded: bool) -> Verdict4:
    return (state.lower(), dead_reason, cursed, wounded)


def _env(token: bool) -> Any:
    return make_env(token=SecretToken(TOKEN) if token else None)


def _transport() -> Any:
    cassette = rec.cassette()
    inner, log = subset_replay_transport(cassette)
    return single_repo_github(inner, log, cassette), log


def _purls() -> dict[str, str]:
    return {name: rec.anchor_purl(name) for name in rec.ANCHORS}


# ----------------------------------------------------------------------------- the surfaces


def _sources(token: bool) -> tuple[SourceResult, ...]:
    transport, log = _transport()
    results, _stats = asyncio.run(
        autopsy_requests(rec.anchor_requests(), _env(token), transport, FakeClock(CLOCK_START))
    )
    assert log.unmatched == []
    return results


def reference(token: bool) -> dict[str, Verdict4]:
    """The shared entry point applied to the signals the sources returned."""
    out: dict[str, Verdict4] = {}
    for name, result in zip(rec.ANCHORS, _sources(token), strict=True):
        assert result.signals is not None, name
        scoring = classify_package(result.signals).scoring
        out[name] = _four(
            scoring.base_state.value, scoring.dead_reason, scoring.cursed, scoring.wounded
        )
    return out


def via_workflow(token: bool) -> dict[str, Verdict4]:
    """The hosted classify step over cached autopsies of the same packages."""
    deps, table, artefacts, _ = make_deps()
    queued_scan(table)
    purls = _purls()
    for result in _sources(token):
        table.put_autopsy(result.input_purl, result_to_json(result))
    key = seed_graph(artefacts, list(purls.values()))
    classify.run({"scanId": SCAN_ID, "asOf": AS_OF.isoformat(), "nodesKey": key}, deps)
    by_purl = {n["purl"]: n for n in table.nodes[SCAN_ID].values()}
    return {
        name: _four(n["state"], n["deadReason"], n["cursed"], n["wounded"])
        for name, purl in purls.items()
        for n in [by_purl[purl]]
    }


def via_cli(token: bool, work: Path) -> dict[str, Verdict4]:
    """``graveyard autopsy --purl ...`` and its JSON report."""
    transport, log = _transport()
    json_path = work / "report.json"
    purls = _purls()
    argv = ["autopsy", "--as-of", AS_OF.isoformat(), "--json", str(json_path), "--all"]
    for purl in purls.values():
        argv += ["--purl", purl]
    code = run(
        argv,
        env=_env(token),
        out=io.StringIO(),
        err=io.StringIO(),
        transport=transport,
        clock=FakeClock(CLOCK_START),
    )
    assert code == 0 and log.unmatched == []
    report = json.loads(json_path.read_text(encoding="utf-8"))
    by_purl = {p["purl"]: p for p in report["packages"]}
    return {
        name: _four(p["state"], p["dead_reason"], p["cursed"], p["wounded"])
        for name, purl in purls.items()
        for p in [by_purl[purl]]
    }


def via_mcp(token: bool) -> dict[str, Verdict4]:
    """The ``autopsy_package`` tool body, one call per package."""
    out: dict[str, Verdict4] = {}
    for name, purl in _purls().items():
        transport, log = _transport()
        doc = tools.run_package(purl, _env(token), transport, FakeClock(CLOCK_START))
        assert log.unmatched == []
        (p,) = doc["packages"]
        out[name] = _four(p["state"], p["dead_reason"], p["cursed"], p["wounded"])
    return out


def hook_outcomes(token: bool) -> dict[str, Checked]:
    """The install-blocker hook's per-package outcome (the input of its block/warn decision)."""
    out: dict[str, Checked] = {}
    for name, purl in _purls().items():
        transport, log = _transport()
        targets = list(parse_install(_install_command(purl)).targets)
        (outcome,) = asyncio.run(
            evaluate(targets, _env(token), transport, FakeClock(CLOCK_START), AS_OF, 10.0)
        )
        assert log.unmatched == []
        assert isinstance(outcome, Checked), (name, outcome)
        out[name] = outcome
    return out


def _install_command(purl: str) -> str:
    eco, rest = purl.removeprefix("pkg:").split("/", 1)
    name, version = rest.rsplit("@", 1)
    return f"npm install {name}@{version}" if eco == "npm" else f"pip install {name}=={version}"


def via_hook(token: bool) -> dict[str, Verdict4]:
    return {
        name: _four(o.state.value, o.dead_reason, o.cursed, o.wounded)
        for name, o in hook_outcomes(token).items()
    }


# ------------------------------------------------------------------------- the anchors tests


@pytest.mark.parametrize("token", [True, False], ids=["token", "no-token"])
def test_the_shared_entry_point_matches_the_table_written_by_hand(token: bool) -> None:
    assert reference(token) == EXPECTED[token]


@pytest.mark.parametrize("token", [True, False], ids=["token", "no-token"])
def test_every_surface_gives_the_same_verdict_on_the_nine_anchors(
    token: bool, tmp_path: Path
) -> None:
    expected = EXPECTED[token]
    assert via_workflow(token) == expected, "workflow classify"
    assert via_cli(token, tmp_path) == expected, "CLI autopsy"
    assert via_mcp(token) == expected, "MCP autopsy_package"
    assert via_hook(token) == expected, "check-install hook"


def test_no_surface_ever_reports_dead_by_score() -> None:
    for token in (True, False):
        for name, (state, dead_reason, _c, _w) in via_workflow(token).items():
            assert (state == "dead") is (dead_reason == "declared"), (name, token)
            assert dead_reason != "score"


@pytest.mark.parametrize("token", [True, False], ids=["token", "no-token"])
def test_the_install_policy_is_the_same_everywhere(token: bool, tmp_path: Path) -> None:
    """BLOCK Dead or Cursed, WARN Ailing or Wounded, else ALLOW; the CLI JSON, the MCP report
    and the hook exit code agree, and a score alone never blocks."""
    expected = {
        name: ("block" if (s == "dead" or c) else "warn" if (s == "ailing" or w) else "allow")
        for name, (s, _r, c, w) in EXPECTED[token].items()
    }
    for name, purl in _purls().items():
        doc = tools.run_package(purl, _env(token), _transport()[0], FakeClock(CLOCK_START))
        assert doc["packages"][0]["install_policy"] == expected[name], ("mcp", name)
    for name, outcome in hook_outcomes(token).items():
        if outcome.gate_eligible:
            assert blocks(outcome) is (expected[name] == "block"), ("hook block", name)
        if expected[name] == "warn":
            assert not blocks(outcome), ("a warned package never blocks", name)
            assert warns(outcome) is outcome.gate_eligible or outcome.wounded, ("hook warn", name)


# ------------------------------------------------------------------ the haunted-house fixture


def _fixture_result() -> SourceResult:
    """``lodash.template@3.6.2`` as a source result, from the recorded node of the fixture."""
    template = json.loads(
        (HAUNTED_DIRS[0] / "grave-lodash.template.json").read_text(encoding="utf-8")
    )
    return result_from_json(
        {
            "input_purl": template["purl"],
            "signals": template["signals"],
            "evidence": template["evidence"],
            "warnings": [],
            "repo": None,
        }
    )


def _template() -> dict[str, Any]:
    loaded = json.loads(
        (HAUNTED_DIRS[0] / "grave-lodash.template.json").read_text(encoding="utf-8")
    )
    assert isinstance(loaded, dict)
    return loaded


def _fixture_four(node: Mapping[str, Any]) -> Verdict4:
    return (node["state"], node["deadReason"], node["cursed"], node["wounded"])


def _fixture_report() -> Report:
    result = _fixture_result()
    opts = parse_args(["autopsy", "--purl", result.input_purl, "--all"], today=date(2026, 11, 22))
    stats = SourceStats(requests={}, failures={}, cache_hits=0, cache_misses=0, s9_skipped=0)
    return rank([None], [result], stats, None, PURL_INPUTS, opts, date(2026, 11, 22))


def test_the_haunted_house_fixture_is_the_same_in_both_places() -> None:
    names = ("scan.json", "graves.json", "grave-lodash.template.json")
    for name in names:
        a = (HAUNTED_DIRS[0] / name).read_bytes()
        b = (HAUNTED_DIRS[1] / name).read_bytes()
        assert a == b, name


def test_lodash_template_has_the_same_verdict_on_every_surface() -> None:
    template = _template()
    hosted: Verdict4 = _fixture_four(template)
    assert hosted == ("dead", "declared", True, False)  # the verdict the hosted product shows

    # the shared entry point
    signals = _fixture_result().signals
    assert signals is not None
    scoring = classify_package(signals).scoring
    assert (
        _four(scoring.base_state.value, scoring.dead_reason, scoring.cursed, scoring.wounded)
        == hosted
    )

    # workflow classify, with the node's recorded exposure
    deps, table, artefacts, _ = make_deps()
    queued_scan(table)
    result = _fixture_result()
    table.put_autopsy(result.input_purl, result_to_json(result))
    key = seed_graph(artefacts, [result.input_purl], {result.input_purl: False})
    classify.run({"scanId": SCAN_ID, "asOf": template["asOf"], "nodesKey": key}, deps)
    (node,) = table.nodes[SCAN_ID].values()
    assert _fixture_four(node) == hosted
    assert node["modelVersion"] == "v2"
    assert (node["mortality"], node["confidence"]) == (
        template["mortality"],
        template["confidence"],
    )

    # CLI and MCP (``finish(report_to_dict(report))``) and the hook
    report = _fixture_report()
    doc = tools.finish(report_to_dict(report))
    (cli_package,) = report_to_dict(report)["packages"]
    (mcp_package,) = doc["packages"]
    for package in (cli_package, mcp_package):
        assert (
            _four(package["state"], package["dead_reason"], package["cursed"], package["wounded"])
            == hosted
        )
        assert (package["mortality"], package["confidence"]) == (
            template["mortality"],
            template["confidence"],
        )
        assert package["install_policy"] == "block"
        assert package["evidence_url"] == template["evidence"]["s1_declared_death"]["source_url"]
    outcome = checked_from_row(report.rows[0], is_range=False)
    assert (
        _four(outcome.state.value, outcome.dead_reason, outcome.cursed, outcome.wounded) == hosted
    )
    assert outcome.state is BaseState.DEAD and install_action(report.rows[0].scoring) == "block"


def test_every_hosted_grave_obeys_model_v2() -> None:
    """The 137 recorded graves: Dead means declared, and a declared reason means Dead."""
    for directory in HAUNTED_DIRS:
        graves = json.loads((directory / "graves.json").read_text(encoding="utf-8"))["items"]
        assert graves
        for grave in graves:
            assert (grave["state"] == "dead") is (grave["deadReason"] == "declared"), grave["purl"]
            assert grave["deadReason"] in (None, "declared"), grave["purl"]
        scan = json.loads((directory / "scan.json").read_text(encoding="utf-8"))
        assert scan["modelVersion"] == "v2"


def test_a_mixed_workflow_scan_of_the_fixture_and_anchors_keeps_per_package_parity() -> None:
    """Classifying the anchors together with ``lodash.template`` changes no package's verdict."""
    deps, table, artefacts, _ = make_deps()
    queued_scan(table)
    results = [*_sources(True), _fixture_result()]
    for result in results:
        table.put_autopsy(result.input_purl, result_to_json(result))
    key = seed_graph(artefacts, [r.input_purl for r in results])
    classify.run({"scanId": SCAN_ID, "asOf": AS_OF.isoformat(), "nodesKey": key}, deps)
    by_purl = {n["purl"]: n for n in table.nodes[SCAN_ID].values()}
    for name, purl in _purls().items():
        assert _fixture_four(by_purl[purl]) == EXPECTED[True][name]
    lodash = by_purl[_fixture_result().input_purl]
    assert _fixture_four(lodash) == ("dead", "declared", True, False)


def test_six_without_a_token_says_unverified_on_every_surface_and_keeps_its_verdict(
    tmp_path: Path,
) -> None:
    """Missing GitHub signals: CLI table, CLI JSON, MCP report and hook each say so in one line.

    The note is information only. The verdict stays Ailing and the policy stays warn; the hook
    neither blocks nor changes its exit code.
    """
    six = rec.anchor_purl("six")
    ailing: Verdict4 = ("ailing", None, False, False)

    # CLI: table row and footer, and the JSON
    transport, log = _transport()
    json_path = tmp_path / "six.json"
    out = io.StringIO()
    code = run(
        ["autopsy", "--purl", six, "--as-of", AS_OF.isoformat(), "--json", str(json_path)],
        env=_env(False),
        out=out,
        err=io.StringIO(),
        transport=transport,
        clock=FakeClock(CLOCK_START),
    )
    assert code == 0 and log.unmatched == []
    row = next(line for line in out.getvalue().splitlines() if "six@1.17.0" in line)
    assert "unverified: no GitHub data" in row
    assert out.getvalue().splitlines()[-1] == "1 unverified, not gated; set GITHUB_TOKEN to verify"
    (cli,) = json.loads(json_path.read_text(encoding="utf-8"))["packages"]

    # MCP tool body
    (mcp,) = tools.run_package(six, _env(False), _transport()[0], FakeClock(CLOCK_START))[
        "packages"
    ]

    for package in (cli, mcp):
        assert (
            _four(package["state"], package["dead_reason"], package["cursed"], package["wounded"])
            == ailing
        )
        assert package["why"].startswith("unverified: no GitHub data")
        assert package["unverified_reason"] == "github data unavailable"
        assert package["gate_eligible"] is False
        assert package["confidence"] < 1.0  # the low confidence the note is about
        assert package["install_policy"] == "warn"  # the note does not change the policy

    # hook: one stdout line, exit 0, same verdict
    outcome = hook_outcomes(False)["six"]
    assert (outcome.state, outcome.dead_reason, outcome.cursed, outcome.wounded) == (
        BaseState.AILING,
        None,
        False,
        False,
    )
    hook_out, hook_err = io.StringIO(), io.StringIO()
    hook_code = run(
        ["check-install", "pip install six==1.17.0", "--as-of", AS_OF.isoformat()],
        env=_env(False),
        out=hook_out,
        err=hook_err,
        transport=_transport()[0],
        clock=FakeClock(CLOCK_START),
    )
    assert hook_code == 0 and hook_err.getvalue() == ""
    assert hook_out.getvalue() == "graveyard: six@1.17.0 unverified (no GitHub data), not gated\n"
