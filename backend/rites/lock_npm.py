"""``package-lock.json`` editor (design 6.4): the one safe edit is removing a leaf package.

A package is a leaf when its entry has no dependencies of its own, appears once, and no other
entry in the file refers to it.
Then deleting its entry (and the matching line of the root and, in lockfile version 2, of the
``dependencies`` mirror) leaves a
lockfile that ``npm ci`` accepts. In every other case the result is ``None`` and the pull request
tells the user which command
to run in their own CI. Nothing here runs a package manager.
"""

from __future__ import annotations

import json
from typing import Any, Final

from rites.manifest_npm import GROUPS, dumps_like

_DEP_KEYS: Final = ("dependencies", "optionalDependencies", "peerDependencies", "devDependencies")
INSTRUCTION: Final = "npm install --package-lock-only --ignore-scripts"


def _mentions(entry: Any, name: str) -> bool:
    return isinstance(entry, dict) and any(
        isinstance(entry.get(k), dict) and name in entry[k] for k in _DEP_KEYS
    )


def _requires_in_mirror(node: Any, name: str) -> bool:
    """Lockfile v2 keeps a legacy ``dependencies`` tree whose entries list ``requires``."""
    if not isinstance(node, dict):
        return False
    for child in node.values():
        if not isinstance(child, dict):
            continue
        requires = child.get("requires")
        if isinstance(requires, dict) and name in requires:
            return True
        if _requires_in_mirror(child.get("dependencies"), name):
            return True
    return False


def remove_leaf(text: str, name: str) -> str | None:
    """The lockfile text without ``name``, or ``None`` when the removal is not a plain leaf
    removal.
    """
    try:
        lock = json.loads(text)
        if not isinstance(lock, dict) or dumps_like(text, lock) != text:
            return None
    except (ValueError, RecursionError):
        return None
    packages = lock.get("packages")
    if (
        lock.get("lockfileVersion") not in (2, 3)
        or not isinstance(packages, dict)
        or "" not in packages
    ):
        return None
    key = f"node_modules/{name}"
    entry = packages.get(key)
    if not isinstance(entry, dict) or _mentions(entry, name):
        return None
    if any(k != key and k.endswith(f"/{key}") for k in packages):  # a nested copy exists
        return None
    if any(
        _mentions(e, name)
        for k, e in packages.items()
        if k not in ("", key) and isinstance(e, dict)
    ):
        return None
    if any(isinstance(entry.get(k), dict) and entry[k] for k in _DEP_KEYS):
        return None
    root = packages[""]
    if not isinstance(root, dict):
        return None
    for group in GROUPS:
        section = root.get(group)
        if isinstance(section, dict):
            section.pop(name, None)
    if any(
        isinstance(root.get(k), dict) and name in root[k] for k in _DEP_KEYS
    ):  # a peer entry of the root
        return None
    del packages[key]
    mirror = lock.get("dependencies")
    if isinstance(mirror, dict):
        if _requires_in_mirror(mirror, name):
            return None
        mirror.pop(name, None)
    return dumps_like(text, lock)
