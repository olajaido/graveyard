"""In-memory ``ScanTable`` and ``Artefacts`` for tests. Not shipped in the Lambda zip."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from typing import Any

from scan.store import UPDATABLE_META, Doc, purl_key


class FakeArtefacts:
    def __init__(self) -> None:
        self.objects: dict[str, bytes] = {}

    def put(self, key: str, body: bytes) -> None:
        self.objects[key] = body

    def get(self, key: str) -> bytes:
        return self.objects[key]


class FakeTable:
    def __init__(self, now: Callable[[], int] | None = None) -> None:
        self.scans: dict[str, Doc] = {}
        self.nodes: dict[str, dict[str, Doc]] = {}
        self.autopsies: dict[str, Doc] = {}
        self.narrations: dict[tuple[str, str], Doc] = {}
        self.tokens: dict[str, int] = {}
        self._now = now or (lambda: 1_763_000_000)

    def create_scan(self, scan_id: str, meta: Mapping[str, Any]) -> None:
        if scan_id in self.scans:
            raise ValueError("exists")
        self.scans[scan_id] = dict(meta)

    def update_scan(self, scan_id: str, **attrs: Any) -> None:
        if set(attrs) - UPDATABLE_META or scan_id not in self.scans:
            raise ValueError("unsupported")
        self.scans[scan_id].update(attrs)

    def get_scan(self, scan_id: str) -> Doc | None:
        return self.scans.get(scan_id)

    def put_nodes(self, scan_id: str, records: Sequence[Mapping[str, Any]]) -> None:
        bucket = self.nodes.setdefault(scan_id, {})
        for record in records:
            bucket[purl_key(record["purl"])] = dict(record)

    def get_node(self, scan_id: str, purl: str) -> Doc | None:
        return self.nodes.get(scan_id, {}).get(purl_key(purl))

    def list_nodes(self, scan_id: str) -> list[Doc]:
        return list(self.nodes.get(scan_id, {}).values())

    def get_autopsies(self, purls: Sequence[str]) -> dict[str, Doc]:
        return {p: self.autopsies[purl_key(p)] for p in purls if purl_key(p) in self.autopsies}

    def put_autopsy(self, purl: str, doc: Mapping[str, Any]) -> None:
        self.autopsies[purl_key(purl)] = dict(doc)

    # The narrate store (weekend-p1 3.6), in memory. The narration items carry the
    # same ``ttl`` field the real table writes, so an expiry can be simulated.
    def set_narrative(self, scan_id: str, purl: str, text: str, source: str, version: str) -> None:
        node = self.get_node(scan_id, purl)
        if node is None:
            return
        node["narrative"] = text
        node["narrativeSource"] = source
        node["narrativeVersion"] = version

    def get_narration(self, purl: str, key: str) -> Doc | None:
        item = self.narrations.get((purl_key(purl), key))
        if item is None or item.get("ttl", 0) <= self._now():
            return None
        return dict(item)

    def put_narration(self, purl: str, key: str, doc: Mapping[str, Any], ttl_seconds: int) -> None:
        merged = dict(doc)
        merged["ttl"] = self._now() + ttl_seconds
        self.narrations[(purl_key(purl), key)] = merged

    def try_spend_tokens(self, day: str, amount: int, cap: int) -> bool:
        current = self.tokens.get(day, 0)
        if current + amount > cap:
            return False
        self.tokens[day] = current + amount
        return True

    def adjust_tokens(self, day: str, delta: int) -> None:
        self.tokens[day] = max(0, self.tokens.get(day, 0) + delta)


class FakeRiteTable:
    """In-memory ``RiteTable``. ``limits`` counts uses per (key, window)."""

    def __init__(self) -> None:
        self.rites: dict[tuple[str, str], Doc] = {}
        self.counts: dict[tuple[str, str], int] = {}

    def put_rite(self, scan_id: str, rite_id: str, item: dict[str, Any]) -> bool:
        current = self.rites.get((scan_id, rite_id))
        if current is not None and current.get("status") == "PR_OPEN":
            return False
        self.rites[(scan_id, rite_id)] = dict(item)
        return True

    def get_rite(self, scan_id: str, rite_id: str) -> Doc | None:
        return self.rites.get((scan_id, rite_id))

    def update_rite(self, scan_id: str, rite_id: str, **attrs: Any) -> None:
        self.rites[(scan_id, rite_id)].update(attrs)

    def hit(self, key: str, window: str, limit: int) -> bool:
        used = self.counts.get((key, window), 0)
        if used >= limit:
            return False
        self.counts[(key, window)] = used + 1
        return True
