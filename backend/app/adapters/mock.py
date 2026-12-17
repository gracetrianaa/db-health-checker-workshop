from __future__ import annotations

import copy
from datetime import datetime, timedelta, timezone
from typing import Any, Sequence

from app.adapters.base import ConnectionTestOutcome
from app.db.models import DatabaseProfile
from app.health.protocols import MonitoringPrivileges

# Deterministic simulated connection-test outcomes per demo scenario.
# No socket is ever opened by this adapter.
_SCENARIO_OUTCOMES: dict[str, ConnectionTestOutcome] = {
    "healthy": ConnectionTestOutcome(
        success=True,
        latency_ms=18,
        server_version="PostgreSQL 16.4 (simulated)",
    ),
    "high_connection_utilization": ConnectionTestOutcome(
        success=True,
        latency_ms=26,
        server_version="PostgreSQL 15.6 (simulated)",
    ),
    "long_running_queries": ConnectionTestOutcome(
        success=True,
        latency_ms=22,
        server_version="PostgreSQL 16.2 (simulated)",
    ),
    "blocking_sessions": ConnectionTestOutcome(
        success=True,
        latency_ms=24,
        server_version="PostgreSQL 16.3 (simulated)",
    ),
    "high_database_size": ConnectionTestOutcome(
        success=True,
        latency_ms=31,
        server_version="PostgreSQL 15.8 (simulated)",
    ),
    "replication_lag": ConnectionTestOutcome(
        success=True,
        latency_ms=19,
        server_version="PostgreSQL 16.4 (simulated)",
    ),
    "inactive_replication_slots": ConnectionTestOutcome(
        success=True,
        latency_ms=21,
        server_version="PostgreSQL 16.1 (simulated)",
    ),
    "unreachable": ConnectionTestOutcome(
        success=False,
        latency_ms=5001,
        error_code="connection_timeout",
        error_message="Simulated: no response from the mock host within the 5 s connection timeout.",
    ),
    "insufficient_privileges": ConnectionTestOutcome(
        success=False,
        latency_ms=14,
        error_code="insufficient_privileges",
        error_message=(
            "Simulated: the mock server accepted the credentials, but the role lacks permission "
            "for the monitoring metadata query."
        ),
    ),
}


class MockConnectionTester:
    """Simulated connection test for fictional demo profiles (data_source = 'mock')."""

    def test(self, profile: DatabaseProfile) -> ConnectionTestOutcome:
        return _SCENARIO_OUTCOMES.get(profile.scenario_key or "healthy", _SCENARIO_OUTCOMES["healthy"])


# ---------------------------------------------------------------------------
# Simulated health-check data for demo profiles (data_source = 'mock').
# Deterministic fictional rows keyed by scenario; no socket is ever opened.
# ---------------------------------------------------------------------------

_SIMULATED_LATENCY_MS: dict[str, int] = {
    "healthy": 18,
    "high_connection_utilization": 26,
    "long_running_queries": 22,
    "blocking_sessions": 24,
    "high_database_size": 31,
    "replication_lag": 19,
    "inactive_replication_slots": 21,
    "unreachable": 5001,
    "insufficient_privileges": 14,
}

_SIMULATED_VERSIONS: dict[str, str] = {
    "healthy": "16.4",
    "high_connection_utilization": "15.6",
    "long_running_queries": "16.2",
    "blocking_sessions": "16.3",
    "high_database_size": "15.8",
    "replication_lag": "16.4",
    "inactive_replication_slots": "16.1",
    "unreachable": "16.4",
    "insufficient_privileges": "15.9",
}

_SIMULATED_CONNECT_ERRORS: dict[str, tuple[str, str]] = {
    "unreachable": (
        "connection_timeout",
        "Simulated: no response from the mock host within the connection timeout.",
    ),
    "insufficient_privileges": (
        "insufficient_privileges",
        "Simulated: the mock server accepted the credentials, but the role lacks permission "
        "for the monitoring metadata query.",
    ),
}


class MockConnectError(Exception):
    """Simulated connection failure for a fictional demo scenario."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def _mock_replica(now: datetime, write_lag: float, flush_lag: float, replay_lag: float) -> dict[str, object]:
    return {
        "application_name": "core-banking-replica-1",
        "client_address": "203.0.113.21",
        "state": "streaming",
        "sync_state": "async",
        "sent_lsn": "5A/8F000000",
        "write_lsn": "5A/8EFFF000",
        "flush_lsn": "5A/8EFFE000",
        "replay_lsn": "5A/8EFFC000",
        "write_lag_seconds": write_lag,
        "flush_lag_seconds": flush_lag,
        "replay_lag_seconds": replay_lag,
        "backend_start": now - timedelta(days=9, hours=3),
        "reply_time": now - timedelta(seconds=1),
    }


def _mock_slot(
    slot_name: str,
    *,
    active: bool,
    wal_status: str,
    retained_wal_bytes: int | None,
    restart_lsn: str = "5A/8E000000",
) -> dict[str, object]:
    return {
        "slot_name": slot_name,
        "slot_type": "physical",
        "active": active,
        "plugin": None,
        "database": None,
        "restart_lsn": restart_lsn,
        "wal_status": wal_status,
        "safe_wal_size": None,
        "retained_wal_bytes": retained_wal_bytes,
    }


def _mock_scenario_rows(profile: DatabaseProfile, scenario: str) -> dict[str, list[dict[str, Any]] | dict[str, Any]]:
    now = datetime.now(timezone.utc)
    latency = _SIMULATED_LATENCY_MS.get(scenario, 18)
    version = _SIMULATED_VERSIONS.get(scenario, "16.4")

    rows: dict[str, Any] = {
        "probe": {"ok": 1, "simulated_latency_ms": latency},
        "metadata": {
            "database_name": profile.database_name,
            "username": profile.username,
            "server_address": "203.0.113.10",
            "server_port": 5432,
            "server_version": f"{version} (simulated)",
            "version_string": (
                f"PostgreSQL {version} (simulated) on x86_64-pc-linux-gnu, "
                "compiled by gcc 12.2.0, 64-bit"
            ),
            "server_started_at": now - timedelta(days=9, hours=3),
        },
        "connections": {
            "current_connections": 38,
            "active_connections": 6,
            "idle_connections": 30,
            "idle_in_transaction_connections": 2,
            "max_connections": 100,
        },
        "size": {"database_name": profile.database_name, "size_bytes": 13_314_000_000},
        "long_queries": [],
        "blocking": [],
        "replication": [_mock_replica(now, 0.05, 0.08, 0.21)],
        "slots": [
            _mock_slot(
                "core_banking_replica_1",
                active=True,
                wal_status="reserved",
                retained_wal_bytes=8_388_608,
            )
        ],
        "activity": {
            "database_name": profile.database_name,
            "active_sessions": 6,
            "committed_transactions": 18_420_391,
            "rolled_back_transactions": 142,
            "deadlocks": 0,
            "blocks_read": 512_340,
            "blocks_hit": 9_823_411,
            "stats_reset": now - timedelta(days=30),
        },
    }

    if scenario == "high_connection_utilization":
        rows["connections"].update(
            {
                "current_connections": 78,
                "active_connections": 14,
                "idle_connections": 62,
                "idle_in_transaction_connections": 2,
            }
        )
        rows["activity"]["active_sessions"] = 14
    elif scenario == "high_database_size":
        rows["size"]["size_bytes"] = 824_633_720_832
    elif scenario == "long_running_queries":
        rows["long_queries"] = [
            {
                "pid": 51234,
                "username": "app_user",
                "application_name": "core-banking-api",
                "client_address": "10.20.4.18",
                "query_start": now - timedelta(seconds=412.4),
                "state": "active",
                "wait_event_type": "IO",
                "wait_event": "DataFileRead",
                "duration_seconds": 412.4,
                "query_text": (
                    "SELECT * FROM transfers WHERE account_id = '1234567890123456' "
                    "AND status = 'PENDING' AND amount > 5000 ORDER BY created_at DESC"
                ),
            },
            {
                "pid": 51877,
                "username": "reporting_user",
                "application_name": "bi-extract",
                "client_address": "10.30.9.22",
                "query_start": now - timedelta(seconds=87.5),
                "state": "active",
                "wait_event_type": "Client",
                "wait_event": "ClientRead",
                "duration_seconds": 87.5,
                "query_text": "SELECT count(*) FROM audit_log WHERE actor_email = 'ops.user@example.internal'",
            },
        ]
        rows["activity"]["active_sessions"] = 8
    elif scenario == "blocking_sessions":
        rows["blocking"] = [
            {
                "blocked_pid": 48213,
                "blocked_username": "app_user",
                "blocked_application_name": "core-banking-api",
                "blocked_client_address": "10.20.4.18",
                "blocked_state": "active",
                "wait_event_type": "Lock",
                "wait_event": "transactionid",
                "blocked_query_start": now - timedelta(seconds=42.5),
                "blocked_query_text": "UPDATE accounts SET balance = balance - 500 WHERE account_id = '1234567890123456'",
                "blocking_pid": 48190,
                "blocking_username": "batch_user",
                "blocking_application_name": "nightly-batch",
                "blocking_state": "idle in transaction",
                "blocking_query_text": "SELECT * FROM accounts WHERE account_id = '9876543210987654' FOR UPDATE",
                "blocking_duration_seconds": 95.0,
                "blocked_duration_seconds": 42.5,
            }
        ]
        rows["activity"]["active_sessions"] = 7
    elif scenario == "replication_lag":
        rows["replication"] = [_mock_replica(now, 2.1, 2.2, 185.4)]
        rows["slots"] = [
            _mock_slot(
                "core_banking_replica_1",
                active=True,
                wal_status="reserved",
                retained_wal_bytes=2_500_000_000,
            )
        ]
    elif scenario == "inactive_replication_slots":
        rows["replication"] = [_mock_replica(now, 0.3, 0.4, 0.6)]
        rows["slots"] = [
            _mock_slot(
                "core_banking_replica_1",
                active=True,
                wal_status="reserved",
                retained_wal_bytes=8_388_608,
            ),
            _mock_slot(
                "reporting_archive_slot",
                active=False,
                wal_status="extended",
                retained_wal_bytes=1_288_490_189,
                restart_lsn="5A/8D000000",
            ),
        ]

    return rows


class MockQuerySession:
    """In-memory query surface returning deterministic fictional rows per scenario."""

    def __init__(self, profile: DatabaseProfile, scenario_key: str | None) -> None:
        self._rows = _mock_scenario_rows(profile, scenario_key or "healthy")

    async def fetch_all(
        self, sql: str, params: Sequence[Any] | None = None
    ) -> list[dict[str, Any]]:
        normalized = " ".join(sql.split())
        if "pg_blocking_pids" in normalized:
            return copy.deepcopy(self._rows["blocking"])
        if "pg_replication_slots" in normalized:
            return copy.deepcopy(self._rows["slots"])
        if "pg_stat_replication" in normalized:
            return copy.deepcopy(self._rows["replication"])
        if "query_text" in normalized:
            return copy.deepcopy(self._rows["long_queries"])
        if "pg_stat_database" in normalized:
            return [copy.deepcopy(self._rows["activity"])]
        if "pg_database_size" in normalized:
            return [copy.deepcopy(self._rows["size"])]
        if "max_connections" in normalized:
            return [copy.deepcopy(self._rows["connections"])]
        if "current_setting('server_version')" in normalized:
            return [copy.deepcopy(self._rows["metadata"])]
        if "SELECT 1 AS ok" in normalized:
            return [copy.deepcopy(self._rows["probe"])]
        return []

    async def fetch_one(
        self, sql: str, params: Sequence[Any] | None = None
    ) -> dict[str, Any] | None:
        rows = await self.fetch_all(sql, params)
        return rows[0] if rows else None

    async def privileges(self) -> MonitoringPrivileges:
        return MonitoringPrivileges(
            is_superuser=False,
            is_pg_monitor=True,
            is_pg_read_all_stats=True,
        )

    async def close(self) -> None:
        return None


class MockHealthAdapter:
    """Simulated health-check adapter for fictional demo profiles."""

    simulated = True

    def __init__(self, profile: DatabaseProfile) -> None:
        self._profile = profile
        self._scenario = profile.scenario_key or "healthy"

    def classify_connect_error(self, exc: Exception) -> tuple[str, str]:
        if isinstance(exc, MockConnectError):
            return exc.code, exc.message
        return "connection_failed", f"Simulated health check failed: {exc}"

    async def connect(self) -> MockQuerySession:
        error = _SIMULATED_CONNECT_ERRORS.get(self._scenario)
        if error is not None:
            raise MockConnectError(*error)
        return MockQuerySession(self._profile, self._scenario)
