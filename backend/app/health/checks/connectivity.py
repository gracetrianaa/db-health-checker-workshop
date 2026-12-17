from __future__ import annotations

import time

from app.health.checks.base import BaseHealthCheck, CheckContext
from app.health.errors import classify_health_query_error, shorten
from app.health.models import CheckEvaluation
from app.health.utils import as_int, iso_timestamp

_PROBE_SQL = "SELECT 1 AS ok"

_METADATA_SQL = """
SELECT current_database() AS database_name,
       current_user AS username,
       inet_server_addr()::text AS server_address,
       inet_server_port() AS server_port,
       current_setting('server_version') AS server_version,
       version() AS version_string,
       pg_postmaster_start_time() AS server_started_at
"""


def _server_version_from(metadata: dict[str, object]) -> str | None:
    server_version = metadata.get("server_version")
    if server_version:
        return str(server_version)
    version_string = metadata.get("version_string")
    if version_string:
        parts = str(version_string).split()
        if len(parts) >= 2 and parts[0].lower() == "postgresql":
            return parts[1]
    return None


class ConnectivityCheck(BaseHealthCheck):
    key = "connectivity"
    name = "Connectivity"
    category = "Availability"
    order = 10
    description = (
        "Verifies that the monitoring role can open a session and execute SELECT 1 against the target "
        "instance, and reports connection latency, PostgreSQL version, and server identity."
    )
    recommendation = (
        "Investigate network reachability, firewall rules, PostgreSQL availability, and the monitoring "
        "role's credentials before running the health check again."
    )
    expected_threshold = "SELECT 1 succeeds within the configured connection timeout"

    async def evaluate(self, ctx: CheckContext) -> CheckEvaluation:
        started = time.perf_counter()
        probe = await ctx.session.fetch_one(_PROBE_SQL)
        measured_ms = max(1, round((time.perf_counter() - started) * 1000))

        if not probe or probe.get("ok") != 1:
            return self.query_failed_evaluation("SELECT 1 did not return the expected result (ok = 1).")

        simulated_latency = as_int(probe.get("simulated_latency_ms"))
        latency_ms = simulated_latency if simulated_latency is not None else measured_ms

        metadata: dict[str, object] = {}
        metadata_error: str | None = None
        try:
            metadata = await ctx.session.fetch_one(_METADATA_SQL) or {}
        except Exception as exc:  # noqa: BLE001 - availability was already proven by SELECT 1
            _, metadata_error = classify_health_query_error(
                exc, statement_timeout_ms=ctx.settings.health_check_statement_timeout_ms
            )

        server_version = _server_version_from(metadata)
        version_string = metadata.get("version_string")
        server_identity = {
            "databaseName": metadata.get("database_name") or ctx.profile.database_name,
            "username": metadata.get("username") or ctx.profile.username,
            "serverAddress": metadata.get("server_address"),
            "serverPort": as_int(metadata.get("server_port")),
            "serverStartedAt": iso_timestamp(metadata.get("server_started_at")),
        }

        actual_value = f"Available \u00b7 {latency_ms} ms"
        if server_version:
            actual_value += f" \u00b7 PostgreSQL {server_version}"

        details = {
            "available": True,
            "latencyMs": latency_ms,
            "serverVersion": server_version,
            "versionString": shorten(str(version_string), 255) if version_string else None,
            "serverIdentity": server_identity,
        }
        if metadata_error:
            details["metadataError"] = metadata_error

        return CheckEvaluation(
            status="HEALTHY",
            actual_value=actual_value,
            value_numeric=float(latency_ms),
            unit="ms",
            details=details,
        )
