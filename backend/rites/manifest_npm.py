"""``package.json`` editor (design 6.4). Removes one dependency without reformatting the file.

The file is parsed, edited and written back with its own indentation and final newline. Before any
edit the editor checks that
writing the unchanged data back gives the original text byte for byte. If not, it refuses
(``UNSUPPORTED_FORMAT``) instead of
reformatting the user's file.
"""

from __future__ import annotations

import json
import re
from typing import Any, Final

from rites.errors import RiteError

GROUPS: Final = ("dependencies", "devDependencies", "optionalDependencies")
_INDENT: Final = re.compile(r'^([ \t]+)"', re.MULTILINE)


def _indent(text: str) -> str:
    match = _INDENT.search(text)
    if match is None:
        raise RiteError("UNSUPPORTED_FORMAT")
    return match.group(1)


def dumps_like(original: str, data: Any) -> str:
    """``data`` written the way ``original`` is written (its indent and its final newline)."""
    out = json.dumps(data, indent=_indent(original), ensure_ascii=False)
    return out + ("\n" if original.endswith("\n") else "")


def load_checked(text: str) -> dict[str, Any]:
    """The parsed object, or ``UNSUPPORTED_FORMAT`` when it would not round-trip."""
    try:
        data = json.loads(text)
        ok = isinstance(data, dict) and dumps_like(text, data) == text
    except (ValueError, RecursionError):
        ok = False
    if not ok:
        raise RiteError("UNSUPPORTED_FORMAT")
    assert isinstance(data, dict)
    return data


def remove_dependency(text: str, name: str) -> tuple[str, list[str]]:
    """``(new text, groups it was removed from)``. ``NOT_DIRECT`` when the package is in no
    dependency group.
    """
    data = load_checked(text)
    removed: list[str] = []
    for group in GROUPS:
        section = data.get(group)
        if isinstance(section, dict) and name in section:
            del section[name]
            removed.append(group)
    if not removed:
        raise RiteError("NOT_DIRECT")
    return dumps_like(text, data), removed
