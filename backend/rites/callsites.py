"""Find the source files that still import a package (design 6.1 step 3). Text search only;
nothing is parsed or run.

Code rewrites are deferred, so a rite is refused while any file imports the package. The search is
deliberately wide: a false
positive costs a refusal, a false negative would leave a broken import in a pull request.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping, Sequence
from typing import Final

JS_EXT: Final = (".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs")
PY_EXT: Final = (".py",)
SKIP_DIRS: Final = frozenset(
    {
        "node_modules",
        ".git",
        "vendor",
        "dist",
        "build",
        "venv",
        ".venv",
        "site-packages",
        "__pycache__",
    }
)
MAX_FILES: Final = 40
MAX_FILE_BYTES: Final = 200_000


def source_paths(entries: Iterable[Mapping[str, object]], ecosystem: str) -> list[str]:
    """Paths of source files worth searching, in name order, from the Git tree entries."""
    ext = JS_EXT if ecosystem == "npm" else PY_EXT
    out: list[str] = []
    for e in entries:
        path = e.get("path")
        size = e.get("size")
        if e.get("type") != "blob" or not isinstance(path, str) or not path.endswith(ext):
            continue
        if set(path.split("/")[:-1]) & SKIP_DIRS:
            continue
        if isinstance(size, int) and size > MAX_FILE_BYTES:
            continue
        out.append(path)
    return sorted(out)


def _js_patterns(names: Sequence[str]) -> list[re.Pattern[str]]:
    alt = "|".join(re.escape(n) for n in names)
    return [re.compile(rf"""['"](?:node:)?(?:{alt})(?:/[^'"]*)?['"]""")]


def _py_patterns(names: Sequence[str]) -> list[re.Pattern[str]]:
    alt = "|".join(re.escape(n) for n in names)
    return [
        re.compile(rf"(?m)^\s*from\s+(?:{alt})(?:\.[\w.]*)?\s+import\b"),
        re.compile(rf"(?m)^\s*import\s+(?:[\w.]+(?:\s+as\s+\w+)?\s*,\s*)*(?:{alt})(?:\.[\w.]*)?\b"),
        re.compile(rf"""['"](?:{alt})(?:\.[\w.]*)?['"]"""),  # import_module("x"), __import__("x")
    ]


def find_uses(ecosystem: str, import_names: Sequence[str], files: Mapping[str, str]) -> list[str]:
    """Paths of ``files`` that import any of ``import_names``."""
    patterns = _js_patterns(import_names) if ecosystem == "npm" else _py_patterns(import_names)
    return sorted(path for path, text in files.items() if any(p.search(text) for p in patterns))
