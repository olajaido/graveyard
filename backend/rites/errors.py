"""Fixed error codes of the rites routes (weekend-rites WR-RITE, WR-PR). Each has one fixed status
and one fixed text.
"""

from __future__ import annotations

from typing import Final

TABLE: Final[dict[str, tuple[int, str]]] = {
    "INVALID_INPUT": (400, "The request is not valid."),
    "NOT_FOUND": (404, "No such rite."),
    "NO_ALTERNATIVE": (422, "Graveyard has no curated replacement for this package yet."),
    "NOT_DIRECT": (
        422,
        "Only a direct dependency can be changed. This package is pulled in by another dependency.",
    ),
    "APP_NOT_INSTALLED": (422, "The Graveyard Rites app is not installed on this repository."),
    "REF_NOT_DEFAULT": (422, "Rites work only on scans of the default branch."),
    "UNSUPPORTED_FORMAT": (
        422,
        "A manifest of this repository is not in a format Graveyard edits without reformatting it.",
    ),
    "CALL_SITES_FOUND": (
        422,
        "The repository still imports this package. Code rewrites are not available yet, "
        "so no change was prepared.",
    ),
    "RITE_TOO_LARGE": (422, "The repository has more files than a rite examines."),
    "RITE_TIMEOUT": (422, "The rite took too long and was stopped."),
    "REPO_NOT_ALLOWED": (
        403,
        "Draft pull requests are limited to the repositories on the allow-list. "
        "You can download the patch.",
    ),
    "PR_DISABLED": (503, "Opening pull requests is paused."),
    "PLAN_CHANGED": (409, "The plan changed since you looked at it. Refresh the plan."),
    "PLAN_STALE": (409, "The repository changed since the plan was made. Refresh the plan."),
    "BRANCH_CONFLICT": (409, "A branch for this rite already exists with other content."),
    "RATE_LIMITED": (429, "Too many pull requests were opened recently. Try again later."),
    "GITHUB_FAILED": (503, "GitHub did not accept the request. Try again later."),
    "INTERNAL": (500, "The rite failed because of an internal error."),
}
CODES: Final[tuple[str, ...]] = tuple(TABLE)


class RiteError(Exception):
    """A refusal with a fixed ``code``. The text is looked up, never built from input."""

    def __init__(self, code: str, retry_after: int | None = None) -> None:
        super().__init__(code)
        if code not in TABLE:
            raise ValueError(code)
        self.code = code
        self.status, self.detail = TABLE[code]
        self.retry_after = retry_after
