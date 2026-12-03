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
        # Only the class name, and for a botocore error the code and the operation name:
        # never a message, which could carry a body (WP1-NAR-9). A narration failure
        # never fails the scan (AU-4, WP1-NAR-6): the graves keep the deterministic cause.
        detail = f"{type(exc).__name__}"
        response = getattr(exc, "response", None)
        if isinstance(response, dict):
            detail += (
                f" code={response.get('Error', {}).get('Code', '')}"
                f" op={getattr(exc, 'operation_name', '')}"
            )
        log.error("narrate failed: %s", detail)
        return {"narrated": 0, "fallback": 0, "skipped": True, "reason": "error"}
