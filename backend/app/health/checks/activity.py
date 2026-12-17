from __future__ import annotations

from app.health.checks.base import BaseHealthCheck, CheckContext
from app.health.errors import is_undefined_column
from app.health.models import CheckEvaluation
from app.health.utils import as_int, iso_timestamp

_ACTIVITY_BASE_SQL = """
SELECT d.datname AS database_name,
       COALESCE(a.active_sessions, 0)::int AS active_sessions,
       COALESCE(s.xact_commit, 0)::bigint AS committed_transactions,
       COALESCE(s.xact_rollback, 0)::bigint AS rolled_back_transactions,
       {deadlocks_column}
       s.blks_read AS blocks_read,
       s.blks_hit AS blocks_hit,
       s.stats_reset AS stats_reset
FROM pg_database AS d
LEFT JOIN (
    SELECT datname, count(*) AS active_sessions
    FROM pg_stat_activity
    WHERE state = 'active' AND backend_type = 'client backend'
    GROUP BY datname
) AS a ON a.datname = d.datname
LEFT JOIN pg_stat_database AS s ON s.datid = d.oid
WHERE d.datname = current_database()
"""

_ACTIVITY_SQL = _ACTIVITY_BASE_SQL.format(deadlocks_column="COALESCE(s.deadlocks, 0)::bigint AS deadlocks,")
_ACTIVITY_FALLBACK_SQL = _ACTIVITY_BASE_SQL.format(deadlocks_column="")


class DatabaseActivityCheck(BaseHealthCheck):
    key = "database_activity"
    name = "Database activity"
    category = "Activity"
    order = 70
    description = (
        "Summarizes active sessions, committed and rolled-back transactions, and deadlocks for the "
        "connected database using pg_stat_activity and pg_stat_database."
    )
    recommendation = (
        "No action is normally required. If rollbacks or deadlocks trend upward, review application "
        "error handling and transaction lock ordering."
    )
    expected_threshold = "Informational \u2014 no threshold is configured for this check"

    async def evaluate(self, ctx: CheckContext) -> CheckEvaluation:
        deadlocks_available = True
        try:
            row = await ctx.session.fetch_one(_ACTIVITY_SQL)
        except Exception as exc:  # noqa: BLE001 - retry without the optional deadlocks column only
            if not is_undefined_column(exc):
                raise
            deadlocks_available = False
            row = await ctx.session.fetch_one(_ACTIVITY_FALLBACK_SQL)

        if row is None:
            return self.query_failed_evaluation("The database activity query returned no rows.")

        database_name = str(row.get("database_name") or ctx.profile.database_name)
        active_sessions = as_int(row.get("active_sessions")) or 0
        committed = as_int(row.get("committed_transactions")) or 0
        rolled_back = as_int(row.get("rolled_back_transactions")) or 0
        deadlocks = as_int(row.get("deadlocks")) if deadlocks_available else None
        if deadlocks_available and "deadlocks" not in row:
            deadlocks_available = False
        if deadlocks_available and deadlocks is None:
            deadlocks = 0

        deadlocks_text = f"{deadlocks:,} deadlocks" if deadlocks_available and deadlocks is not None else "deadlocks unavailable"
        actual_value = (
            f"{database_name}: {active_sessions:,} active sessions \u00b7 {committed:,} committed \u00b7 "
            f"{rolled_back:,} rolled back \u00b7 {deadlocks_text}"
        )

        return CheckEvaluation(
            status="HEALTHY",
            actual_value=actual_value,
            value_numeric=float(active_sessions),
            unit="sessions",
            details={
                "databaseName": database_name,
                "activeSessions": active_sessions,
                "committedTransactions": committed,
                "rolledBackTransactions": rolled_back,
                "deadlocks": deadlocks,
                "deadlocksAvailable": deadlocks_available,
                "blocksRead": as_int(row.get("blocks_read")),
                "blocksHit": as_int(row.get("blocks_hit")),
                "statsReset": iso_timestamp(row.get("stats_reset")),
            },
        )
