"""Terminal-safe text (CLI-OUT-8, D13). Pure: no I/O."""

from __future__ import annotations

import re
import unicodedata

REPLACEMENT = "\ufffd"

# Bidirectional embeddings/overrides (U+202A-U+202E) and isolates (U+2066-U+2069).
_BIDI_CONTROLS = frozenset(
    [chr(cp) for cp in range(0x202A, 0x202F)] + [chr(cp) for cp in range(0x2066, 0x206A)]
)


def _is_forbidden(char: str) -> bool:
    # Category Cc covers C0, DEL and C1. Other format characters (e.g. ZWJ) are kept.
    return char in _BIDI_CONTROLS or unicodedata.category(char) == "Cc"


def sanitise(text: str) -> str:
    """Replace control and bidi-control characters with U+FFFD.

    Length preserving and idempotent (U+FFFD is category So, never forbidden).
    """
    return "".join(REPLACEMENT if _is_forbidden(char) else char for char in text)


_EVIDENCE_HOSTS = (
    "api.deps.dev",
    "api.github.com",
    "api.npmjs.org",
    "api.osv.dev",
    "api.securityscorecards.dev",
    "pypi.org",
    "pypistats.org",
    "registry.npmjs.org",
)
_EVIDENCE_URL = re.compile(
    r"https://(?:" + "|".join(re.escape(h) for h in _EVIDENCE_HOSTS) + r")/[A-Za-z0-9._~/%@:+-]*"
)
MAX_EVIDENCE_URL = 140


def safe_evidence_url(url: str | None) -> str | None:
    """``url`` if it is a plain https link to one of the fixed source hosts, else ``None``.

    The hook prints this link as evidence. Only the sources the product itself queries are
    allowed, with a strict character set and no query string or fragment, so no link a hostile
    package name could shape (another host, userinfo, spaces, controls) is ever shown.
    """
    if url is None or len(url) > MAX_EVIDENCE_URL or _EVIDENCE_URL.fullmatch(url) is None:
        return None
    return url
