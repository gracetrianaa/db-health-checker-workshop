from __future__ import annotations

from app.health.checks.base import BaseHealthCheck, CheckContext
from app.health.models import CheckEvaluation
from app.health.sanitize import build_query_preview
from app.health.utils import as_float, as_int, format_seconds, iso_timestamp

_QUERY_PREVIEW_LENGTH = 200
_MAX_ROWS = 50

_BLOCKING_SESSIONS_SQL = """
SELECT blocked.pid AS blocked_pid,
       blocked.usename AS blocked_username,
       blocked.application_name AS blocked_application_name,
       blocked.client_addr::text AS blocked_client_address,
       blocked.state AS blocked_state,
       blocked.wait_event_type AS wait_event_type,
       blocked.wait_event AS wait_event,
       blocked.query_start AS blocked_query_start,
       blocked.query AS blocked_query_text,
       blocker.pid AS blocking_pid,
       blocker.usename AS blocking_username,
       blocker.application_name AS blocking_application_name,
       blocker.state AS blocking_state,
       blocker.query AS blocking_query_text,
       EXTRACT(EPOCH FROM (clock_timestamp() - COALESCE(
           blocker.xact_start, blocker.query_start, blocker.backend_start
       )))::double precision AS blocking_duration_seconds,
       EXTRACT(EPOCH FROM (clock_timestamp() - COALESCE(
           blocked.query_start, blocked.xact_start, blocked.backend_start
       )))::double precision AS blocked_duration_seconds
FROM pg_stat_activity AS blocked
CROSS JOIN LATERAL unnest(pg_blocking_pids(blocked.pid)) AS blocking(pid)
JOIN pg_stat_activity AS blocker ON blocker.pid = blocking.pid
WHERE blocked.pid <> pg_backend_pid()
  AND blocker.pid <> pg_backend_pid()
  AND blocked.wait_event_type = 'Lock'
ORDER BY blocking_duration_seconds DESC
LIMIT %s
"""


class BlockingSessionCheck(BaseHealthCheck):
    key = "blocking_sessions"
    name = "Blocking sessions"
    category = "Concurrency"
    order = 50
    description = (
        "Finds lock waits and the sessions blocking them using pg_stat_activity and "
        "pg_blocking_pids(). Query previews are masked before being stored or returned."
    )
    recommendation = (
        "Identify the blocking transaction and review application transaction boundaries and lock "
        "ordering. Terminate a blocker with pg_terminate_backend only with owner approval."
    )
    expected_threshold = "Healthy with no blocking locks; warning when any blocking lock exists; critical above 300 s"

    async def evaluate(self, ctx: CheckContext) -> CheckEvaluation:
        privileges = await ctx.session.privileges()
        if not privileges.can_view_all_sessions:
            return self.permission_denied_evaluation(
                requirement=(
                    "The monitoring role cannot see other sessions in pg_stat_activity, so blocking "
                    "sessions may be hidden. Grant pg_monitor (recommended) or pg_read_all_stats to the "
                    "monitoring role."
                )
            )

        critical_seconds = ctx.settings.blocking_session_critical_seconds
        rows = await ctx.session.fetch_all(_BLOCKING_SESSIONS_SQL, (_MAX_ROWS,))

        sessions: list[dict[str, object]] = []
        blocked_pids: set[int] = set()
        max_blocking_duration = 0.0
        for row in rows:
            blocking_duration = as_float(row.get("blocking_duration_seconds")) or 0.0
            blocked_duration = as_float(row.get("blocked_duration_seconds")) or 0.0
            max_blocking_duration = max(max_blocking_duration, blocking_duration)
            blocked_pid = as_int(row.get("blocked_pid"))
            if blocked_pid is not None:
                blocked_pids.add(blocked_pid)
            blocked_preview, blocked_truncated = build_query_preview(
                row.get("blocked_query_text"), max_length=_QUERY_PREVIEW_LENGTH
            )
            blocking_preview, blocking_truncated = build_query_preview(
                row.get("blocking_query_text"), max_length=_QUERY_PREVIEW_LENGTH
            )
            sessions.append(
                {
                    "blockedPid": blocked_pid,
                    "blockingPid": as_int(row.get("blocking_pid")),
                    "username": row.get("blocked_username"),
                    "blockingUsername": row.get("blocking_username"),
                    "applicationName": row.get("blocked_application_name"),
                    "blockingApplicationName": row.get("blocking_application_name"),
                    "clientAddress": row.get("blocked_client_address"),
                    "state": row.get("blocked_state"),
                    "blockingState": row.get("blocking_state"),
                    "waitEventType": row.get("wait_event_type"),
                    "waitEvent": row.get("wait_event"),
                    "blockedQueryStart": iso_timestamp(row.get("blocked_query_start")),
                    "blockingDurationSeconds": round(blocking_duration, 3),
                    "blockedDurationSeconds": round(blocked_duration, 3),
                    "blockedQueryPreview": blocked_preview,
                    "blockedQueryTruncated": blocked_truncated,
                    "blockingQueryPreview": blocking_preview,
                    "blockingQueryTruncated": blocking_truncated,
                }
            )

        blocked_session_count = len(blocked_pids)
        blocking_pair_count = len(sessions)

        if not sessions:
            status = "HEALTHY"
            actual_value = "No blocking sessions detected"
        else:
            status = "CRITICAL" if max_blocking_duration > critical_seconds else "WARNING"
            session_label = "session" if blocked_session_count == 1 else "sessions"
            pair_label = "pair" if blocking_pair_count == 1 else "pairs"
            actual_value = (
                f"{blocked_session_count} blocked {session_label} across {blocking_pair_count} blocking "
                f"{pair_label} (longest block {format_seconds(max_blocking_duration)})"
            )

        return CheckEvaluation(
            status=status,
            actual_value=actual_value,
            value_numeric=round(max_blocking_duration, 3),
            unit="seconds",
            threshold_warning=0.0,
            threshold_critical=critical_seconds,
            expected_threshold=(
                "Healthy when no sessions are blocked; warning when any blocking lock is detected; "
                f"critical when blocking lasts above {critical_seconds:g} s"
            ),
            details={
                "blockingPairCount": blocking_pair_count,
                "blockedSessionCount": blocked_session_count,
                "maxBlockingDurationSeconds": round(max_blocking_duration, 3),
                "thresholds": {"warningSeconds": 0.0, "criticalSeconds": critical_seconds},
                "limit": _MAX_ROWS,
                "monitoringSessionExcluded": True,
                "literalsMasked": True,
                "sessions": sessions,
            },
        )
