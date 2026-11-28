"""No production code reaches the model v1 scorer; every surface goes through ``core.verdict``.

Model v1 stays for the closed evaluation only: ``backend/eval`` (reproducibility) and
``backend/core/scoring`` itself (the frozen v1 and v2 modules; v2 is v1 with one rule changed,
so ``core/scoring/v2`` imports v1's ``score_package``). Test files are not production code.
"""

from __future__ import annotations

import ast
from collections.abc import Iterator
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[2]
SKIP_TOP = {".venv", ".hypothesis", "__pycache__", "eval"}
# v1 entry points: the scorer, the v1-default weights loader, the model switch, v1 internals.
V1_NAMES = {"score_package", "load_weights", "load_model", "DEFAULT_WEIGHTS_PATH"}
V1_MODULES = {
    "core.scoring.score",
    "core.scoring.classify",
    "core.scoring.normalise",
    "core.scoring.priority",
    "core.scoring.versions",
}


def _production_files() -> Iterator[Path]:
    for path in sorted(BACKEND.rglob("*.py")):
        rel = path.relative_to(BACKEND)
        parts = rel.parts
        if parts[0] in SKIP_TOP or ".venv" in parts or "tests" in parts:
            continue
        if rel.as_posix().startswith("core/scoring/") or path.name == "conftest.py":
            continue
        yield path


def _v1_imports(source: str) -> list[str]:
    found: list[str] = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.ImportFrom) and node.module:
            if node.module in V1_MODULES:
                found.append(node.module)
            if node.module in ("core.scoring", "core.scoring.weights"):
                found.extend(f"{node.module}.{a.name}" for a in node.names if a.name in V1_NAMES)
        elif isinstance(node, ast.Import):
            found.extend(a.name for a in node.names if a.name in V1_MODULES)
    return found


def test_production_code_has_files_to_check() -> None:
    names = {p.relative_to(BACKEND).as_posix() for p in _production_files()}
    assert {"core/verdict.py", "cli/pipeline.py", "workflow/classify.py"} <= names
    assert not any(n.startswith(("eval/", "core/scoring/")) for n in names)


def test_no_production_module_imports_the_v1_scorer() -> None:
    offenders = {
        p.relative_to(BACKEND).as_posix(): hits
        for p in _production_files()
        if (hits := _v1_imports(p.read_text(encoding="utf-8")))
    }
    assert offenders == {}


def test_the_checker_catches_each_way_in() -> None:
    for source in (
        "from core.scoring import score_package\n",
        "from core.scoring.weights import load_weights\n",
        "from core.scoring.score import compute_mortality\n",
        "import core.scoring.classify\n",
        "from core.scoring.versions import load_model\n",
    ):
        assert _v1_imports(source), source
    for source in (
        "from core.scoring import sort_results\n",
        "from core.scoring.types import Signals\n",
        "from core.scoring.v2 import score_package_v2\n",
        "from core.verdict import classify_package\n",
    ):
        assert _v1_imports(source) == [], source


def test_every_surface_calls_the_shared_entry_point() -> None:
    callers = {
        "workflow/classify.py": "classify_package",
        "cli/pipeline.py": "classify_all",
        "cli/gate.py": "classify_package",
        "core/sources/resting.py": "classify_package",
    }
    for rel, name in callers.items():
        text = (BACKEND / rel).read_text(encoding="utf-8")
        assert "from core.verdict import" in text and name in text, rel
    # MCP and the hook have no scoring path of their own: they run ``cli.pipeline``.
    assert "cli.pipeline" in (BACKEND / "mcp_server/tools.py").read_text(encoding="utf-8")
    assert "from cli.pipeline import" in (BACKEND / "cli/check_install.py").read_text(
        encoding="utf-8"
    )
