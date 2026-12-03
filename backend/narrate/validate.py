"""The deterministic output checks (WP1-NAR-5). Every check must pass or the package
gets the fallback. The checks run before any narrative is stored or shown."""

from __future__ import annotations

import re
from collections.abc import Iterable
from typing import Final

from narrate.evidence import Payload, allowed_numbers, package_name

MAX_CHARS: Final = 320
MAX_SENTENCES: Final = 2

_URL: Final = re.compile(r"(https?://|www\.|://|\b[a-z0-9.-]+\.(com|net|org|io|dev)\b)", re.I)
_MARKDOWN: Final = re.compile(r"(\]\(|`|\*\*|^#|\[)")
_HTML: Final = re.compile(r"<[a-zA-Z/!?]|&[a-z]+;")
# Command phrases only, never a bare ecosystem or tool name: "npm " alone rejected
# "The time-stamp npm package ..." as a command (live false positive, 3 Dec 2026).
# Every entry is a full command phrase a reader could paste into a shell.
_COMMANDS: Final = (
    "npm install",
    "npm i ",
    "npm ci",
    "npm uninstall",
    "npm remove",
    "npx ",
    "pnpm add",
    "pnpm install",
    "pnpm remove",
    "yarn add",
    "yarn install",
    "yarn remove",
    "pip install",
    "pip uninstall",
    "pip3 install",
    "pip3 uninstall",
    "uv add",
    "uv pip ",
    "curl ",
    "wget ",
    "sudo ",
    "rm -rf",
    "| sh",
    "| bash",
    "chmod ",
    "eval(",
    "import ",
)
_SENTENCE_SPLIT: Final = re.compile(r"[.!?]+(?:\s|$)")
_DIGITS: Final = re.compile(r"\d+")
# The shortest other-name that is checked: shorter tokens collide with ordinary words.
_MIN_NAME: Final = 3


def reason(text: object, payload: Payload, other_names: Iterable[str], nonce: str) -> str | None:
    """Why ``text`` is rejected, or ``None`` when it may be shown (WP1-NAR-5)."""
    if not isinstance(text, str):
        return "empty"
    if not text.strip():
        return "empty"
    if len(text) > MAX_CHARS:
        return "length"
    if nonce and nonce in text:
        return "nonce"
    if "<evidence" in text or "</evidence" in text or "evidence nonce=" in text:
        return "delimiters"
    if _URL.search(text):
        return "url"
    if _MARKDOWN.search(text) or _HTML.search(text):
        return "formatting"
    if any(cmd in text for cmd in _COMMANDS):
        return "command"
    sentences = [s for s in _SENTENCE_SPLIT.split(text.strip()) if s.strip()]
    if len(sentences) > MAX_SENTENCES:
        return "sentences"
    allowed = allowed_numbers(payload)
    for run in _DIGITS.findall(text):
        if int(run) not in allowed:
            return "number"
    # The package name, if mentioned, must be the right one: no other package of this
    # scan may be named in this one's narrative.
    name = package_name(payload)
    for other in other_names:
        if other != name and len(other) >= _MIN_NAME and other in text:
            return "name"
    return None
