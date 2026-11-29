"""Feature flags (weekend-rites WR-FLAG-1 to WR-FLAG-3). Pure: the names and the parsing, no I/O.

A flag is the SSM parameter ``/graveyard/<env>/flags/<name>`` with the value ``on`` or ``off``.
Anything
else, and any failure to read it, means off (fail closed).
"""

from __future__ import annotations

from typing import Final

FLAGS: Final[tuple[str, ...]] = (
    "rites",
    "seal",
    "narrate",
    "report",
    "upload",
    "vigil",
    "seance",
    "necromancy",
    "vigil-schedule",
)


def parse_flag(value: object) -> bool:
    """True only for the exact text ``on`` (surrounding whitespace ignored)."""
    return isinstance(value, str) and value.strip() == "on"
