from __future__ import annotations

from app.health.checks.base import BaseHealthCheck, CheckContext
from app.health.models import CheckEvaluation
from app.health.utils import as_float, as_int, format_bytes, format_seconds, iso_timestamp

_REPLICATION_SQL = """
SELECT application_name,
       client_addr::text AS client_address,
       state,
       sync_state,
       sent_lsn::text AS sent_lsn,
       write_lsn::text AS write_lsn,
       flush_lsn::text AS flush_lsn,
       replay_lsn::text AS replay_lsn,
       EXTRACT(EPOCH FROM write_lag)::double precision AS write_lag_seconds,
       EXTRACT(EPOCH FROM flush_lag)::double precision AS flush_lag_seconds,
       EXTRACT(EPOCH FROM replay_lag)::double precision AS replay_lag_seconds,
       backend_start,
       reply_time
FROM pg_stat_replication
ORDER BY application_name
"""

_SLOTS_SQL = """
SELECT slot_name,
       slot_type,
       active,
       plugin,
       database,
       restart_lsn::text AS restart_lsn,
       wal_status,
       safe_wal_size,
       CASE WHEN restart_lsn IS NULL THEN NULL
            ELSE pg_wal_lsn_diff(pg_current_wal_lsn(), restart_lsn)::bigint
       END AS retained_wal_bytes
FROM pg_replication_slots
ORDER BY slot_name
"""


def _replica_lags(row: dict[str, object]) -> tuple[float | None, float | None, float | None]:
    return (
        as_float(row.get("write_lag_seconds")),
        as_float(row.get("flush_lag_seconds")),
        as_float(row.get("replay_lag_seconds")),
    )


class ReplicationHealthCheck(BaseHealthCheck):
    key = "replication_health"
    name = "Replication health"
    category = "Replication"
    order = 60
    description = (
        "Inspects streaming replication connections (pg_stat_replication) and replication slots "
        "(pg_replication_slots) for replication state, write/flush/replay lag, inactive slots, lost "
        "WAL, and excessive retained WAL."
    )
    recommendation = (
        "Check standby connectivity and WAL receiver processes, restart inactive slot consumers, and "
        "recreate or drop slots with lost WAL. Review wal_keep_size and slot retention if WAL is "
        "retained excessively."
    )
    expected_threshold = (
        "Streaming replicas with lag at or below 30 s (critical above 120 s); no inactive slots, lost "
        "WAL, or retained WAL above 1.0 GB (critical above 5.0 GB)"
    )

    async def evaluate(self, ctx: CheckContext) -> CheckEvaluation:
        privileges = await ctx.session.privileges()
        if not privileges.can_view_all_sessions:
            return self.permission_denied_evaluation(
                requirement=(
                    "The monitoring role cannot inspect replication metadata in pg_stat_replication and "
                    "pg_replication_slots. Grant pg_monitor (recommended) or pg_read_all_stats to the "
                    "monitoring role."
                )
            )

        lag_warn = ctx.settings.replication_lag_warn_seconds
        lag_critical = ctx.settings.replication_lag_critical_seconds
        wal_warn = ctx.settings.replication_wal_retention_warn_bytes
        wal_critical = ctx.settings.replication_wal_retention_critical_bytes
        expected_threshold = (
            f"Streaming replicas with lag at or below {lag_warn:g} s (warning above {lag_warn:g} s, "
            f"critical above {lag_critical:g} s); no inactive slots or lost WAL; retained WAL at or below "
            f"{format_bytes(wal_warn)} (warning above {format_bytes(wal_warn)}, critical above "
            f"{format_bytes(wal_critical)})"
        )

        replica_rows = await ctx.session.fetch_all(_REPLICATION_SQL)
        slot_rows = await ctx.session.fetch_all(_SLOTS_SQL)

        if not replica_rows and not slot_rows:
            return CheckEvaluation(
                status="NOT_APPLICABLE",
                actual_value="Not applicable \u2014 no streaming replicas or replication slots configured",
                expected_threshold="Not applicable when pg_stat_replication and pg_replication_slots are both empty",
                recommendation=(
                    "No action required. Streaming replication and replication slots are not configured on "
                    "this instance."
                ),
                details={
                    "replicationConnectionCount": 0,
                    "slotCount": 0,
                    "maxLagSeconds": None,
                    "maxRetainedWalBytes": None,
                    "replicas": [],
                    "slots": [],
                    "issues": {"warning": [], "critical": []},
                    "thresholds": {
                        "lagWarningSeconds": lag_warn,
                        "lagCriticalSeconds": lag_critical,
                        "walRetentionWarningBytes": wal_warn,
                        "walRetentionCriticalBytes": wal_critical,
                    },
                },
            )

        warning_issues: list[str] = []
        critical_issues: list[str] = []
        replicas: list[dict[str, object]] = []
        max_lag: float | None = None

        for row in replica_rows:
            write_lag, flush_lag, replay_lag = _replica_lags(row)
            app_name = row.get("application_name") or "unnamed"
            state = row.get("state") or "unknown"
            measured_lags = [lag for lag in (write_lag, flush_lag, replay_lag) if lag is not None]
            replica_max_lag = max(measured_lags) if measured_lags else None
            if replica_max_lag is not None:
                max_lag = replica_max_lag if max_lag is None else max(max_lag, replica_max_lag)
            replicas.append(
                {
                    "applicationName": row.get("application_name"),
                    "clientAddress": row.get("client_address"),
                    "state": state,
                    "syncState": row.get("sync_state"),
                    "sentLsn": row.get("sent_lsn"),
                    "writeLsn": row.get("write_lsn"),
                    "flushLsn": row.get("flush_lsn"),
                    "replayLsn": row.get("replay_lsn"),
                    "writeLagSeconds": round(write_lag, 3) if write_lag is not None else None,
                    "flushLagSeconds": round(flush_lag, 3) if flush_lag is not None else None,
                    "replayLagSeconds": round(replay_lag, 3) if replay_lag is not None else None,
                    "backendStart": iso_timestamp(row.get("backend_start")),
                    "replyTime": iso_timestamp(row.get("reply_time")),
                }
            )
            if state != "streaming":
                warning_issues.append(f"Replica '{app_name}' is in state '{state}'")
            if replica_max_lag is not None:
                if replica_max_lag > lag_critical:
                    critical_issues.append(
                        f"Replica '{app_name}' lag is {format_seconds(replica_max_lag)} "
                        f"(above {lag_critical:g} s)"
                    )
                elif replica_max_lag > lag_warn:
                    warning_issues.append(
                        f"Replica '{app_name}' lag is {format_seconds(replica_max_lag)} "
                        f"(above {lag_warn:g} s)"
                    )

        slots: list[dict[str, object]] = []
        max_retained: int | None = None
        inactive_slots: list[str] = []
        lost_wal_slots: list[str] = []
        unreserved_slots: list[str] = []

        for row in slot_rows:
            slot_name = str(row.get("slot_name") or "unnamed")
            active = bool(row.get("active"))
            wal_status = row.get("wal_status")
            retained = as_int(row.get("retained_wal_bytes"))
            if retained is not None:
                max_retained = retained if max_retained is None else max(max_retained, retained)
            slots.append(
                {
                    "slotName": slot_name,
                    "slotType": row.get("slot_type"),
                    "active": active,
                    "plugin": row.get("plugin"),
                    "database": row.get("database"),
                    "restartLsn": row.get("restart_lsn"),
                    "walStatus": wal_status,
                    "safeWalSizeBytes": as_int(row.get("safe_wal_size")),
                    "retainedWalBytes": retained,
                    "retainedWalHuman": format_bytes(retained) if retained is not None else None,
                }
            )
            if not active:
                inactive_slots.append(slot_name)
                warning_issues.append(f"Replication slot '{slot_name}' is inactive")
            if wal_status == "lost":
                lost_wal_slots.append(slot_name)
                critical_issues.append(f"Replication slot '{slot_name}' has lost required WAL (wal_status = lost)")
            elif wal_status == "unreserved":
                unreserved_slots.append(slot_name)
                warning_issues.append(
                    f"Replication slot '{slot_name}' WAL is unreserved and may be removed (wal_status = unreserved)"
                )
            if retained is not None:
                if retained > wal_critical:
                    critical_issues.append(
                        f"Replication slot '{slot_name}' retains {format_bytes(retained)} of WAL "
                        f"(above {format_bytes(wal_critical)})"
                    )
                elif retained > wal_warn:
                    warning_issues.append(
                        f"Replication slot '{slot_name}' retains {format_bytes(retained)} of WAL "
                        f"(above {format_bytes(wal_warn)})"
                    )

        if critical_issues:
            status = "CRITICAL"
        elif warning_issues:
            status = "WARNING"
        else:
            status = "HEALTHY"

        replica_label = "replica" if len(replicas) == 1 else "replicas"
        slot_label = "slot" if len(slots) == 1 else "slots"
        if status == "HEALTHY":
            parts = [f"{len(replicas)} streaming {replica_label}", f"{len(slots)} active {slot_label}"]
            if max_lag is not None:
                parts.append(f"max lag {format_seconds(max_lag)}")
            if max_retained is not None:
                parts.append(f"retained WAL {format_bytes(max_retained)}")
            actual_value = " \u00b7 ".join(parts)
        else:
            issues = critical_issues + warning_issues
            shown = "; ".join(issues[:3])
            if len(issues) > 3:
                shown += f"; +{len(issues) - 3} more"
            actual_value = shown

        return CheckEvaluation(
            status=status,
            actual_value=actual_value,
            value_numeric=round(max_lag, 3) if max_lag is not None else None,
            unit="seconds" if max_lag is not None else None,
            threshold_warning=lag_warn,
            threshold_critical=lag_critical,
            expected_threshold=expected_threshold,
            details={
                "replicationConnectionCount": len(replicas),
                "slotCount": len(slots),
                "maxLagSeconds": round(max_lag, 3) if max_lag is not None else None,
                "maxRetainedWalBytes": max_retained,
                "inactiveSlots": inactive_slots,
                "lostWalSlots": lost_wal_slots,
                "unreservedWalSlots": unreserved_slots,
                "replicas": replicas,
                "slots": slots,
                "issues": {"warning": warning_issues, "critical": critical_issues},
                "thresholds": {
                    "lagWarningSeconds": lag_warn,
                    "lagCriticalSeconds": lag_critical,
                    "walRetentionWarningBytes": wal_warn,
                    "walRetentionCriticalBytes": wal_critical,
                },
            },
        )
