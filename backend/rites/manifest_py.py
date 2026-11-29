"""``requirements.txt`` editor (design 6.4): removes the requirement lines of one package, every
other byte kept.
"""

from __future__ import annotations

import re
from typing import Final

from rites.catalog import normalise
from rites.errors import RiteError

_REQUIREMENT: Final = re.compile(
    r"^\s*([A-Za-z0-9][A-Za-z0-9._-]*)\s*(?:\[[^\]]*\])?\s*(?:[=<>!~;@\s\\]|$)"
)


def remove_requirement(text: str, name: str) -> str:
    """The text without the lines (and their hash continuation lines) of ``name``. ``NOT_DIRECT`` if
    none.
    """
    wanted = normalise("pypi", name)
    lines = text.splitlines(keepends=True)
    out: list[str] = []
    removed = 0
    index = 0
    while index < len(lines):
        line = lines[index]
        stripped = line.lstrip()
        match = None if stripped.startswith(("#", "-")) else _REQUIREMENT.match(line)
        if match is not None and normalise("pypi", match.group(1)) == wanted:
            removed += 1
            while lines[index].rstrip("\r\n").endswith("\\") and index + 1 < len(lines):
                index += 1  # a continuation line (for example --hash=...)
            index += 1
            continue
        out.append(line)
        index += 1
    if removed == 0:
        raise RiteError("NOT_DIRECT")
    return "".join(out)
