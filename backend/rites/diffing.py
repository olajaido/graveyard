"""Unified diffs for the preview and the patch download (design 6.1 step 4)."""

from __future__ import annotations

import difflib

NO_NEWLINE = "\\ No newline at end of file\n"


def _lines(text: str) -> list[str]:
    lines = text.splitlines(keepends=True)
    if lines and not lines[-1].endswith("\n"):
        lines[-1] += "\n" + NO_NEWLINE
    return lines


def unified(path: str, old: str, new: str) -> tuple[str, int, int]:
    """``(diff text, additions, deletions)`` for one modified file; empty text when nothing
    changed.
    """
    diff = list(difflib.unified_diff(_lines(old), _lines(new), f"a/{path}", f"b/{path}", n=3))
    add = sum(1 for line in diff if line.startswith("+") and not line.startswith("+++"))
    delete = sum(1 for line in diff if line.startswith("-") and not line.startswith("---"))
    return "".join(diff), add, delete
