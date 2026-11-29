from __future__ import annotations

from typing import Any

import pytest

from core.scan.ids import new_scan_id
from rites.errors import RiteError
from rites.ops import RitesDeps
from rites.tests.fakes import FakeRepo, haunted_house
from scan.fakes import FakeArtefacts, FakeRiteTable, FakeTable

NOW = 1_763_000_000.0
PARAMS = {
    "rites/allowed-repos": "olajaido/haunted-house",
    "rites/pr-enabled": "true",
    "rites/pr-per-hour": "10",
    "rites/pr-per-repo-per-hour": "3",
}
NPM_NODE: dict[str, Any] = {
    "purl": "pkg:npm/querystring@0.2.1",
    "direct": True,
    "services": ["."],
    "state": "dead",
    "deadReason": "deprecated",
    "modelVersion": "v2",
    "signals": None,
    "repo": None,
}
PY_NODE: dict[str, Any] = {
    "purl": "pkg:pypi/argparse@1.4.0",
    "direct": True,
    "services": ["services/worker"],
    "state": "dead",
    "deadReason": "archived",
    "modelVersion": "v2",
    "signals": None,
    "repo": None,
}


class Env:
    def __init__(
        self, files: dict[str, str] | None = None, params: dict[str, str] | None = None
    ) -> None:
        self.scan_id = new_scan_id(int(NOW * 1000), bytes(range(10)), bytes(range(8)))
        self.repo = FakeRepo(files if files is not None else haunted_house())
        self.scans, self.rites, self.artefacts = FakeTable(), FakeRiteTable(), FakeArtefacts()
        self.params = {**PARAMS, **(params or {})}
        self.metrics: list[tuple[str, tuple[Any, ...], dict[str, Any]]] = []
        self.installed = True
        self.clock = NOW
        self.scans.create_scan(
            self.scan_id,
            {
                "scanId": self.scan_id,
                "source": {"type": "github", "repo": "olajaido/haunted-house"},
                "services": [
                    {"id": ".", "manifests": [{"ecosystem": "npm", "path": "package-lock.json"}]},
                    {
                        "id": "services/worker",
                        "manifests": [
                            {"ecosystem": "pypi", "path": "services/worker/requirements.txt"}
                        ],
                    },
                ],
            },
        )
        self.scans.put_nodes(self.scan_id, [NPM_NODE, PY_NODE])

    def api_for(self, repo: Any) -> FakeRepo:
        if not self.installed:
            raise RiteError("APP_NOT_INSTALLED")
        return self.repo

    def deps(self) -> RitesDeps:
        return RitesDeps(
            scans=self.scans,
            rites=self.rites,
            artefacts=self.artefacts,
            param=self.params.__getitem__,
            api_for=self.api_for,
            now=lambda: self.clock,
            metric=lambda name, value, *a, **k: self.metrics.append((name, (value, *a), k)),
        )


@pytest.fixture
def env() -> Env:
    return Env()
