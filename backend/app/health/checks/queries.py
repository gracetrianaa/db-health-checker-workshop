from __future__ import annotations

from app.health.checks.base import BaseHealthCheck, CheckContext
from app.health.models import CheckEvaluation
from app.health.sanitize import build_query_preview
from app.health.utils import as_float, as_int, format_seconds, iso_timestamp

_QUERY_PREVIEW_LENGTH = 200
_MAX_ROWS = 20

# Long-running, non-idle client queries. The monitoring session itself is
# excluded with pg_backend_pid(); thresholds and row limit are parameters.
_LONG_RUNNING_QUERIES_SQL = """
SELECT pid,
       usename AS username,
       application_name,
       client_addr::text AS client_address,
       query_start,
       state,
       wait_event_type,
       wait_event,
       EXTRACT(EPOCH FROM (clock_timestamp() - query_start))::double precision AS duration_seconds,
       query AS query_text
FROM pg_stat_activity
WHERE pid <> pg_backend_pid()
  AND backend_type = 'client backend'
  AND state IS DISTINCT FROM 'idle'
  AND query_start IS NOT NULL
  AND EXTRACT(EPOCH FROM (clock_timestamp() - query_start)) > %s
ORDER BY duration_seconds DESC
LIMIT %s
"""


class LongRunningQueryCheck(BaseHealthCheck):
    key = "long_running_queries"
    name = "Long-running queries"
    category = "Performance"
    order = 40
    description = (
        "Detects non-idle client queries whose runtime exceeds the warning threshold using "
        "pg_stat_activity. The current monitoring session is excluded and query literals are masked "
        "before the preview is stored or returned."
    )
    recommendation = (
        "Review the execution plan, indexes, and lock waits for the listed queries. Cancel or terminate "
        "a backend only after confirming impact with the owning team."
    )
    expected_threshold = "Warning above 60 seconds; critical above 300 seconds"

    async def evaluate(self, ctx: CheckContext) -> CheckEvaluation:
        privileges = await ctx.session.privileges()
        if not privileges.can_view_all_sessions:
            return self.permission_denied_evaluation(
                requirement=(
                    "The monitoring role cannot see other sessions' queries in pg_stat_activity, so "
                    "long-running queries may be hidden. Grant pg_monitor (recommended) or "
                    "pg_read_all_stats to the monitoring role."
                )
            )

        warn_seconds = ctx.settings.long_running_query_warn_seconds
        critical_seconds = ctx.settings.long_running_query_critical_seconds
        rows = await ctx.session.fetch_all(_LONG_RUNNING_QUERIES_SQL, (warn_seconds, _MAX_ROWS))

        queries: list[dict[str, object]] = []
        max_duration = 0.0
        for row in rows:
            duration = as_float(row.get("duration_seconds")) or 0.0
            max_duration = max(max_duration, duration)
            preview, truncated = build_query_preview(row.get("query_text"), max_length=_QUERY_PREVIEW_LENGTH)
            queries.append(
                {
                    "pid": as_int(row.get("pid")),
                    "username": row.get("username"),
                    "applicationName": row.get("application_name"),
                    "clientAddress": row.get("client_address"),
                    "queryStart": iso_timestamp(row.get("query_start")),
                    "durationSeconds": round(duration, 3),
                    "state": row.get("state"),
                    "waitEventType": row.get("wait_event_type"),
                    "waitEvent": row.get("wait_event"),
                    "queryPreview": preview,
                    "queryTruncated": truncated,
                }
            )

        if max_duration > critical_seconds:
            status = "CRITICAL"
        elif max_duration > warn_seconds:
            status = "WARNING"
        else:
            status = "HEALTHY"

        if not queries:
            actual_value = f"No queries running longer than {warn_seconds:g} s"
        else:
            label = "query" if len(queries) == 1 else "queries"
            actual_value = (
                f"{len(queries)} {label} running longer than {warn_seconds:g} s "
                f"(longest {format_seconds(max_duration)})"
            )

        return CheckEvaluation(
            status=status,
            actual_value=actual_value,
            value_numeric=round(max_duration, 3),
            unit="seconds",
            threshold_warning=warn_seconds,
            threshold_critical=critical_seconds,
            expected_threshold=(
                f"Warning above {warn_seconds:g} s; critical above {critical_seconds:g} s; idle and "
                "monitoring sessions are excluded"
            ),
            details={
                "queryCount": len(queries),
                "maxDurationSeconds": round(max_duration, 3),
                "thresholds": {"warningSeconds": warn_seconds, "criticalSeconds": critical_seconds},
                "limit": _MAX_ROWS,
                "monitoringSessionExcluded": True,
                "literalsMasked": True,
                "queries": queries,
            },
        )
