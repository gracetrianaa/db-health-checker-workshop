from __future__ import annotations

from app.health.checks.base import BaseHealthCheck, CheckContext
from app.health.models import CheckEvaluation
from app.health.utils import as_int

_CONNECTIONS_SQL = """
SELECT
    (SELECT count(*) FROM pg_stat_activity
      WHERE backend_type = 'client backend')::int AS current_connections,
    (SELECT count(*) FROM pg_stat_activity
      WHERE backend_type = 'client backend' AND state = 'active')::int AS active_connections,
    (SELECT count(*) FROM pg_stat_activity
      WHERE backend_type = 'client backend' AND state = 'idle')::int AS idle_connections,
    (SELECT count(*) FROM pg_stat_activity
      WHERE backend_type = 'client backend'
        AND state = 'idle in transaction')::int AS idle_in_transaction_connections,
    (SELECT setting::int FROM pg_settings WHERE name = 'max_connections') AS max_connections
"""


class ConnectionUtilizationCheck(BaseHealthCheck):
    key = "connection_utilization"
    name = "Connection utilization"
    category = "Capacity"
    order = 20
    description = (
        "Measures current client connections against max_connections using pg_stat_activity and "
        "pg_settings. Utilization = (current connections / max_connections) * 100."
    )
    recommendation = (
        "Review connection pooling (for example PgBouncer), application pool sizes, and idle or leaked "
        "sessions before considering a higher max_connections."
    )
    expected_threshold = "Healthy below 70%; warning 70% to 85%; critical above 85%"

    async def evaluate(self, ctx: CheckContext) -> CheckEvaluation:
        row = await ctx.session.fetch_one(_CONNECTIONS_SQL)
        if row is None:
            return self.query_failed_evaluation("The connection utilization query returned no rows.")

        current = as_int(row.get("current_connections")) or 0
        active = as_int(row.get("active_connections")) or 0
        idle = as_int(row.get("idle_connections")) or 0
        idle_in_transaction = as_int(row.get("idle_in_transaction_connections")) or 0
        max_connections = as_int(row.get("max_connections"))

        if max_connections is None or max_connections <= 0:
            return self.query_failed_evaluation(
                "max_connections could not be determined from pg_settings."
            )

        warn_pct = ctx.settings.connection_utilization_warn_pct
        critical_pct = ctx.settings.connection_utilization_critical_pct
        utilization = (current / max_connections) * 100
        rounded = round(utilization, 2)

        if utilization > critical_pct:
            status = "CRITICAL"
        elif utilization >= warn_pct:
            status = "WARNING"
        else:
            status = "HEALTHY"

        return CheckEvaluation(
            status=status,
            actual_value=f"{rounded:.2f}% ({current} of {max_connections} connections)",
            value_numeric=rounded,
            unit="%",
            threshold_warning=warn_pct,
            threshold_critical=critical_pct,
            expected_threshold=(
                f"Healthy below {warn_pct:g}%; warning {warn_pct:g}% to {critical_pct:g}%; "
                f"critical above {critical_pct:g}%"
            ),
            details={
                "currentConnections": current,
                "activeConnections": active,
                "idleConnections": idle,
                "idleInTransactionConnections": idle_in_transaction,
                "maxConnections": max_connections,
                "utilizationPct": rounded,
                "formula": "(current_connections / max_connections) * 100",
                "thresholds": {"warningPct": warn_pct, "criticalPct": critical_pct},
            },
        )
