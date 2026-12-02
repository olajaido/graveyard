"""The narrate task handler (WP1-NAR-1): one Lambda invocation per scan, after
Classify. The flag and the kill switch are read through the runtime; the flag off
makes the step a no-op (WP1-NAR-10) and the kill switch leaves the templates only.
A narration failure never fails the scan: the handler always returns (AU-4)."""

from __future__ import annotations

import logging
from typing import Any

log = logging.getLogger("graveyard")


def handler(event: dict[str, Any], context: object) -> dict[str, Any]:
    from narrate import run as narrate_run
    from workflow import runtime

    scan_id = event.get("scanId")
    if isinstance(scan_id, str):
        runtime.logger().set_correlation_id(scan_id[:64])
    try:
        return narrate_run.run(event, runtime.narrate_deps())
    except Exception as exc:
        # Only the class name is logged: a message could carry evidence text (WP1-NAR-9).
        log.error("narrate failed: %s", type(exc).__name__)
        return {"narrated": 0, "fallback": 0, "skipped": True}
