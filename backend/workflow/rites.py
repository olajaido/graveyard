"""The rites function (spec weekend-rites): ``plan`` and ``open_pr``, invoked by the api function.

It returns ``{"ok": true, "result": ...}`` or ``{"ok": false, "status": ..., "code": ...}``.
Only fixed codes leave this function: never a message from GitHub, a token, a file or a diff.
"""

from __future__ import annotations

import logging
from typing import Any

from rites.errors import RiteError
from rites.ops import RitesDeps, do_open_pr, do_plan

log = logging.getLogger("graveyard")


def run(event: dict[str, Any], deps: RitesDeps) -> dict[str, Any]:
    op = event.get("op")
    try:
        if op == "plan":
            result = do_plan(
                deps,
                scan_id=str(event.get("scanId")),
                purl=str(event.get("purl")),
                rite_type=str(event.get("type")),
            )
        elif op == "open_pr":
            result = do_open_pr(
                deps,
                scan_id=str(event.get("scanId")),
                rite_id=str(event.get("riteId")),
                plan_digest=str(event.get("planDigest")),
            )
        else:
            raise RiteError("INVALID_INPUT")
    except RiteError as exc:
        return {"ok": False, "status": exc.status, "code": exc.code, "retryAfter": exc.retry_after}
    except Exception as exc:
        log.error("rites failed: %s", type(exc).__name__)  # the class name only
        return {"ok": False, "status": 500, "code": "INTERNAL", "retryAfter": None}
    return {"ok": True, "result": result}


def handler(event: dict[str, Any], context: object) -> dict[str, Any]:
    from workflow import runtime

    scan_id = event.get("scanId")
    if isinstance(scan_id, str):
        runtime.logger().set_correlation_id(scan_id[:64])
    return run(event, runtime.rites_deps())
