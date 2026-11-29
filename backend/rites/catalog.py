"""The curated alternatives file (WR-RITE-1, MVP: the e18e dataset is deferred)."""

from __future__ import annotations

import functools
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Final

import yaml

DATA: Final = Path(__file__).parent / "data" / "alternatives.yaml"
CLASSES: Final = ("native", "removal")
_NAME: Final = re.compile(r"[A-Za-z0-9._-]{1,214}")


@dataclass(frozen=True)
class Alternative:
    ecosystem: str
    name: str
    kind: str  # native or removal
    replacement: str
    import_names: tuple[str, ...]
    note: str


def normalise(ecosystem: str, name: str) -> str:
    """PyPI names compare under PEP 503; npm names compare as written (lower case)."""
    if ecosystem == "pypi":
        return re.sub(r"[-_.]+", "-", name).lower()
    return name.lower()


@functools.cache
def load(path: Path = DATA) -> dict[tuple[str, str], Alternative]:
    raw = yaml.safe_load(path.read_text())
    if not isinstance(raw, list):
        raise ValueError("alternatives.yaml must be a list")
    out: dict[tuple[str, str], Alternative] = {}
    for entry in raw:
        eco, name, kind = entry["ecosystem"], entry["name"], entry["class"]
        names = tuple(entry["import_names"])
        if eco not in ("npm", "pypi") or kind not in CLASSES or not _NAME.fullmatch(name):
            raise ValueError(f"bad entry: {name}")
        if not names or not all(isinstance(n, str) and _NAME.fullmatch(n) for n in names):
            raise ValueError(f"bad import_names: {name}")
        key = (eco, normalise(eco, name))
        if key in out:
            raise ValueError(f"duplicate entry: {name}")
        out[key] = Alternative(
            eco, name, kind, str(entry["replacement"]), names, str(entry["note"])
        )
    return out


def find(ecosystem: str, name: str) -> Alternative | None:
    return load().get((ecosystem, normalise(ecosystem, name)))
