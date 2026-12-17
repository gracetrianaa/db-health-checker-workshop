from __future__ import annotations

import asyncio

_STATEMENT_TIMEOUT_MARKERS = (
    "statement timeout",
    "canceling statement due to statement timeout",
    "query canceled",
)
_PERMISSION_MARKERS = (
    "permission denied",
    "insufficient privilege",
    "must be superuser",
    "must be a member of",
)
_TIMEOUT_SQLSTATES = {"57014"}
_PERMISSION_SQLSTATES = {"42501"}
_UNDEFINED_COLUMN_SQLSTATES = {"42703"}


class ReadOnlySqlViolation(ValueError):
    """Raised when code attempts to run a statement outside the read-only allowlist."""


def shorten(message: str, limit: int) -> str:
    collapsed = " ".join(str(message).split())
    if len(collapsed) <= limit:
        return collapsed
    return collapsed[: limit - 1] + "\u2026"


def sqlstate_of(exc: BaseException) -> str | None:
    diag = getattr(exc, "diag", None)
    return getattr(exc, "sqlstate", None) or getattr(diag, "sqlstate", None)


def is_statement_timeout(exc: BaseException) -> bool:
    if isinstance(exc, (TimeoutError, asyncio.TimeoutError)):
        return True
    lowered = str(exc).lower()
    if any(marker in lowered for marker in _STATEMENT_TIMEOUT_MARKERS):
        return True
    return sqlstate_of(exc) in _TIMEOUT_SQLSTATES and "statement timeout" in lowered


def is_permission_denied(exc: BaseException) -> bool:
    lowered = str(exc).lower()
    if sqlstate_of(exc) in _PERMISSION_SQLSTATES:
        return True
    return any(marker in lowered for marker in _PERMISSION_MARKERS)


def is_undefined_column(exc: BaseException) -> bool:
    return sqlstate_of(exc) in _UNDEFINED_COLUMN_SQLSTATES


def classify_health_query_error(exc: BaseException, *, statement_timeout_ms: int) -> tuple[str, str]:
    """Map a check query failure to a stable code and user-safe explanation."""

    if is_statement_timeout(exc):
        return (
            "statement_timeout",
            (
                f"The check query exceeded the {statement_timeout_ms} ms statement timeout. "
                "The instance may be under heavy load or blocked; the check was stopped without affecting the target."
            ),
        )
    if is_permission_denied(exc):
        return (
            "insufficient_privileges",
            (
                "The monitoring role does not have permission to read this metadata. "
                "Grant pg_monitor (recommended) or pg_read_all_stats to the monitoring role."
            ),
        )
    raw = str(exc) or exc.__class__.__name__
    return ("query_failed", f"The check query failed: {shorten(raw, 300)}")


def recommendation_for_error(error_code: str | None, *, fallback: str) -> str:
    if error_code == "insufficient_privileges":
        return (
            "Grant the monitoring role pg_monitor (recommended; includes pg_read_all_stats) or grant "
            "pg_read_all_stats directly, then run the health check again."
        )
    if error_code == "statement_timeout":
        return (
            "Re-run the check when the instance is less busy, or increase HEALTH_CHECK_STATEMENT_TIMEOUT_MS "
            "if the metadata query is expected to take longer."
        )
    if error_code == "not_evaluated":
        return "Resolve the connectivity failure, then run the health check again."
    return fallback
