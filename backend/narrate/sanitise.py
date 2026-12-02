"""Untrusted-string cleaning for the narrate evidence payload (WP1-NAR-3).

Every string that is not a date, a number, a boolean, a purl or a value from a fixed
list passes through :func:`clean` before it enters the payload: control and format
characters out (that removes bidi overrides and tag characters), 200 characters at
most. The nonce and the delimiter text are removed at prompt-build time
(:func:`remove_forbidden`), because the nonce only exists per call.
"""

from __future__ import annotations

import unicodedata
from collections.abc import Iterable
from typing import Final

MAX_UNTRUSTED: Final = 200


def _unwanted(ch: str) -> bool:
    # Every Unicode category that starts with C: control (Cc), format (Cf, the bidi
    # overrides and tag characters among them), surrogate (Cs), private use (Co) and
    # unassigned (Cn). Line and paragraph separators (Zl, Zp) go too: they can smuggle
    # a line break. None of them may carry meaning into a prompt.
    category = unicodedata.category(ch)
    return category.startswith("C") or category in ("Zl", "Zp")


def clean(text: str, limit: int = MAX_UNTRUSTED) -> str:
    """A third-party string made harmless: no control or format characters, cut to ``limit``."""
    if not isinstance(text, str):
        return ""
    kept = "".join(ch for ch in text if not _unwanted(ch))
    return kept[:limit]


def remove_forbidden(text: str, forbidden: Iterable[str]) -> str:
    """Every occurrence of each forbidden substring removed (the nonce and the delimiters)."""
    out = text
    for bad in forbidden:
        if bad:
            out = out.replace(bad, "")
    return out


def is_clean(text: str) -> bool:
    """True when ``text`` holds no control or format character (the property of :func:`clean`)."""
    return not any(_unwanted(ch) for ch in text)
