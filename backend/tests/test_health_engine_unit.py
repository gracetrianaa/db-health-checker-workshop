from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from types import SimpleNamespace
from typing import Any, Callable, Sequence

import pytest

from app.adapters.postgresql import PostgresHealthAdapter, assert_read_only_sql
from app.core.config import Settings
from app.db.models import DatabaseProfile
from app.health.checks import ALL_CHECKS
from app.health.checks.activity import DatabaseActivityCheck
from app.health.checks.base import BaseHealthCheck, CheckContext
from app.health.checks.connections import ConnectionUtilizationCheck
from app.health.checks.connectivity import ConnectivityCheck
from app.health.checks.locks import BlockingSessionCheck
from app.health.checks.queries import LongRunningQueryCheck
from app.health.checks.replication import ReplicationHealthCheck
from app.health.checks.storage import DatabaseSizeCheck
from app.health.engine import HealthCheckEngine
from app.health.errors import ReadOnlySqlViolation, classify_health_query_error
from app.health.protocols import MonitoringPrivileges
from app.health.sanitize import build_query_preview, mask_query_literals


class FakePgError(Exception):
    def __init__(self, message: str, *, sqlstate: str | None = None) -> None:
        super().__init__(message)
        self.sqlstate = sqlstate


class FakeQuerySession:
    """In-memory QuerySession used to unit test checks without a database."""

    def __init__(
        self,
        handler: Callable[[str, Sequence[Any] | None], list[dict[str, Any]]],
        *,
        privileges: MonitoringPrivileges | Exception | None = None,
    ) -> None:
        self._handler = handler
        self._privileges = (
            privileges
            if privileges is not None
            else MonitoringPrivileges(is_superuser=False, is_pg_monitor=True, is_pg_read_all_stats=True)
        )
        self.closed = False
        self.calls: list[tuple[str, Sequence[Any] | None]] = []

    async def fetch_all(
        self, sql: str, params: Sequence[Any] | None = None
    ) -> list[dict[str, Any]]:
        self.calls.append((sql, params))
        return self._handler(sql, params)

    async def fetch_one(
        self, sql: str, params: Sequence[Any] | None = None
    ) -> dict[str, Any] | None:
        rows = await self.fetch_all(sql, params)
        return rows[0] if rows else None

    async def privileges(self) -> MonitoringPrivileges:
        if isinstance(self._privileges, Exception):
            raise self._privileges
        return self._privileges

    async def close(self) -> None:
        self.closed = True


def run(coro: Any) -> Any:
    return asyncio.run(coro)


def make_profile(**overrides: Any) -> DatabaseProfile:
    values: dict[str, Any] = {
        "name": "core-banking-test",
        "environment": "development",
        "host": "127.0.0.1",
        "port": 5432,
        "database_name": "core_banking",
        "username": "sentinel_ro",
        "data_source": "live",
        "scenario_key": None,
        "tls_mode": "prefer",
        "is_enabled": True,
        "last_status": "UNKNOWN",
    }
    values.update(overrides)
    return DatabaseProfile(**values)


def make_settings(**overrides: Any) -> Settings:
    values: dict[str, Any] = {"postgres_password": "unit-test-password"}
    values.update(overrides)
    return Settings(**values)


def default_rows(sql: str, _params: Sequence[Any] | None = None) -> list[dict[str, Any]]:
    normalized = " ".join(sql.split())
    if "SELECT 1 AS ok" in normalized:
        return [{"ok": 1, "simulated_latency_ms": 12}]
    if "current_setting('server_version')" in normalized:
        return [
            {
                "database_name": "core_banking",
                "username": "sentinel_ro",
                "server_address": "10.0.0.5",
                "server_port": 5432,
                "server_version": "16.4",
                "version_string": "PostgreSQL 16.4 on x86_64-pc-linux-gnu",
                "server_started_at": datetime(2026, 12, 1, tzinfo=timezone.utc),
            }
        ]
    if "max_connections" in normalized:
        return [
            {
                "current_connections": 10,
                "active_connections": 2,
                "idle_connections": 8,
                "idle_in_transaction_connections": 0,
                "max_connections": 100,
            }
        ]
    if "pg_database_size" in normalized:
        return [{"database_name": "core_banking", "size_bytes": 1073741824}]
    if "query_text" in normalized or "pg_blocking_pids" in normalized:
        return []
    if "pg_stat_replication" in normalized or "pg_replication_slots" in normalized:
        return []
    if "pg_stat_database" in normalized:
        return [
            {
                "database_name": "core_banking",
                "active_sessions": 3,
                "committed_transactions": 100,
                "rolled_back_transactions": 1,
                "deadlocks": 0,
                "blocks_read": 10,
                "blocks_hit": 90,
                "stats_reset": None,
            }
        ]
    if "pg_roles" in normalized:
        return [{"is_superuser": False, "is_pg_monitor": True, "is_pg_read_all_stats": True}]
    return []


def evaluate(check: BaseHealthCheck, session: FakeQuerySession, settings: Settings | None = None) -> Any:
    context = CheckContext(session=session, profile=make_profile(), settings=settings or make_settings())
    return run(check.evaluate(context))


# ---------------------------------------------------------------------------
# Read-only SQL guard and live adapter
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT 1 AS ok",
        "  select current_database()",
        "WITH x AS (SELECT 1) SELECT * FROM x",
        "SHOW max_connections",
    ],
)
def test_read_only_guard_accepts_single_read_statements(sql: str) -> None:
    assert_read_only_sql(sql)


@pytest.mark.parametrize(
    "sql",
    [
        "",
        "   ",
        "SELECT 1; SELECT 2",
        "SELECT 1;",
        "UPDATE accounts SET balance = 0",
        "DELETE FROM accounts",
        "INSERT INTO accounts VALUES (1)",
        "DROP TABLE accounts",
        "ALTER TABLE accounts ADD COLUMN x int",
        "TRUNCATE accounts",
        "CREATE TABLE evil (id int)",
        "GRANT ALL ON accounts TO PUBLIC",
        "VACUUM pg_stat_activity",
        "WITH deleted AS (DELETE FROM accounts RETURNING *) SELECT * FROM deleted",
        "SELECT pg_terminate_backend(123)",
    ],
)
def test_read_only_guard_rejects_non_read_statements(sql: str) -> None:
    with pytest.raises(ReadOnlySqlViolation):
        assert_read_only_sql(sql)


class FakeCursor:
    def __init__(self, description: list[Any] | None, rows: list[tuple[Any, ...]]) -> None:
        self.description = description
        self._rows = rows

    async def fetchall(self) -> list[tuple[Any, ...]]:
        return list(self._rows)

    async def fetchone(self) -> tuple[Any, ...] | None:
        return self._rows[0] if self._rows else None


def _columns(*names: str) -> list[Any]:
    return [SimpleNamespace(name=name) for name in names]


class FakeAsyncConnection:
    def __init__(self) -> None:
        self.execute_calls: list[tuple[str, Any]] = []
        self.closed = False

    async def execute(self, sql: str, params: Any = None) -> FakeCursor:
        self.execute_calls.append((sql, params))
        normalized = " ".join(sql.split())
        if "set_config('statement_timeout'" in normalized:
            return FakeCursor(_columns("set_config", "set_config", "set_config"), [("5000ms", "2000ms", "on")])
        if "SELECT 1 AS ok" in normalized:
            return FakeCursor(_columns("ok"), [(1,)])
        if "pg_roles" in normalized:
            return FakeCursor(
                _columns("is_superuser", "is_pg_monitor", "is_pg_read_all_stats"),
                [(False, True, False)],
            )
        return FakeCursor(None, [])

    async def close(self) -> None:
        self.closed = True


def test_live_adapter_sets_read_only_timeouts_and_maps_rows(monkeypatch: pytest.MonkeyPatch) -> None:
    import app.adapters.postgresql as postgresql_adapter

    fake_connection = FakeAsyncConnection()
    captured: dict[str, Any] = {}

    async def fake_connect(conninfo: str, autocommit: bool = False) -> FakeAsyncConnection:
        captured["conninfo"] = conninfo
        captured["autocommit"] = autocommit
        return fake_connection

    monkeypatch.setattr(postgresql_adapter.AsyncConnection, "connect", fake_connect)

    adapter = PostgresHealthAdapter(
        make_profile(tls_mode="require"),
        password="S3cret!Passw0rd",
        connect_timeout_seconds=4.2,
        statement_timeout_ms=5000,
    )
    assert adapter.simulated is False
    session = run(adapter.connect())

    setup_sql, setup_params = fake_connection.execute_calls[0]
    assert "set_config('statement_timeout', %s, false)" in setup_sql
    assert "set_config('lock_timeout', %s, false)" in setup_sql
    assert "set_config('default_transaction_read_only', 'on', false)" in setup_sql
    assert setup_params == ("5000ms", "2000ms")
    assert captured["autocommit"] is True
    conninfo = captured["conninfo"]
    assert "host=127.0.0.1" in conninfo
    assert "application_name=db-sentinel-health-check" in conninfo
    assert "connect_timeout=5" in conninfo
    assert "sslmode=require" in conninfo

    assert run(session.fetch_one("SELECT 1 AS ok")) == {"ok": 1}
    privileges = run(session.privileges())
    assert privileges.is_pg_monitor is True
    assert privileges.can_view_all_sessions is True
    privileged_calls = [sql for sql, _ in fake_connection.execute_calls if "pg_roles" in sql]
    assert len(privileged_calls) == 1
    run(session.privileges())
    assert len([sql for sql, _ in fake_connection.execute_calls if "pg_roles" in sql]) == 1

    execute_count = len(fake_connection.execute_calls)
    with pytest.raises(ReadOnlySqlViolation):
        run(session.fetch_one("DELETE FROM accounts"))
    assert len(fake_connection.execute_calls) == execute_count

    run(session.close())
    assert fake_connection.closed is True


def test_live_adapter_closes_connection_when_session_setup_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    import app.adapters.postgresql as postgresql_adapter

    class FailingConnection(FakeAsyncConnection):
        async def execute(self, sql: str, params: Any = None) -> FakeCursor:
            raise FakePgError("permission denied to set parameter", sqlstate="42501")

    failing = FailingConnection()

    async def fake_connect(conninfo: str, autocommit: bool = False) -> FailingConnection:
        return failing

    monkeypatch.setattr(postgresql_adapter.AsyncConnection, "connect", fake_connect)

    adapter = PostgresHealthAdapter(
        make_profile(), password="pw", connect_timeout_seconds=3, statement_timeout_ms=5000
    )
    with pytest.raises(FakePgError):
        run(adapter.connect())
    assert failing.closed is True


def test_classify_health_query_error() -> None:
    code, details = classify_health_query_error(
        FakePgError("canceling statement due to statement timeout", sqlstate="57014"),
        statement_timeout_ms=2500,
    )
    assert code == "statement_timeout"
    assert "2500 ms" in details

    code, details = classify_health_query_error(
        FakePgError('permission denied for table pg_stat_activity', sqlstate="42501"),
        statement_timeout_ms=5000,
    )
    assert code == "insufficient_privileges"
    assert "pg_monitor" in details

    code, details = classify_health_query_error(
        FakePgError("unexpected backend failure"), statement_timeout_ms=5000
    )
    assert code == "query_failed"
    assert "unexpected backend failure" in details


def test_query_literal_masking_and_preview() -> None:
    masked = mask_query_literals(
        "SELECT * FROM transfers WHERE account_id = '1234567890123456' AND amount > 5000 "
        "AND body = $$secret$$ AND tag = $tag$x$tag$"
    )
    assert "1234567890123456" not in masked
    assert "5000" not in masked
    assert "secret" not in masked
    assert "'?'" in masked
    assert ">" in masked and "?" in masked

    preview, truncated = build_query_preview(" SELECT  *\n FROM t WHERE p = 'hunter2' ", max_length=200)
    assert preview == "SELECT * FROM t WHERE p = '?'"
    assert truncated is False

    long_preview, truncated = build_query_preview("SELECT " + "a, " * 120, max_length=50)
    assert truncated is True
    assert long_preview is not None and len(long_preview) == 50 and long_preview.endswith("\u2026")


# ---------------------------------------------------------------------------
# Individual checks
# ---------------------------------------------------------------------------


def test_connectivity_check_reports_latency_version_and_identity() -> None:
    result = evaluate(ConnectivityCheck(), FakeQuerySession(default_rows))
    assert result.status == "HEALTHY"
    assert result.actual_value == "Available \u00b7 12 ms \u00b7 PostgreSQL 16.4"
    assert result.value_numeric == 12.0
    assert result.unit == "ms"
    assert result.details["latencyMs"] == 12
    assert result.details["serverVersion"] == "16.4"
    assert result.details["serverIdentity"]["databaseName"] == "core_banking"
    assert result.details["serverIdentity"]["serverAddress"] == "10.0.0.5"


def test_connectivity_check_stays_healthy_when_metadata_query_fails() -> None:
    def handler(sql: str, params: Sequence[Any] | None) -> list[dict[str, Any]]:
        if "current_setting('server_version')" in " ".join(sql.split()):
            raise FakePgError("permission denied", sqlstate="42501")
        return default_rows(sql, params)

    result = evaluate(ConnectivityCheck(), FakeQuerySession(handler))
    assert result.status == "HEALTHY"
    assert result.actual_value == "Available \u00b7 12 ms"
    assert "metadataError" in result.details
    assert result.details["serverVersion"] is None


@pytest.mark.parametrize(
    ("current", "max_connections", "expected_status", "expected_value"),
    [
        (69, 100, "HEALTHY", 69.0),
        (70, 100, "WARNING", 70.0),
        (85, 100, "WARNING", 85.0),
        (86, 100, "CRITICAL", 86.0),
        (78, 100, "WARNING", 78.0),
    ],
)
def test_connection_utilization_thresholds(
    current: int, max_connections: int, expected_status: str, expected_value: float
) -> None:
    def handler(sql: str, params: Sequence[Any] | None) -> list[dict[str, Any]]:
        if "max_connections" in sql:
            return [
                {
                    "current_connections": current,
                    "active_connections": 5,
                    "idle_connections": current - 5,
                    "idle_in_transaction_connections": 0,
                    "max_connections": max_connections,
                }
            ]
        return default_rows(sql, params)

    result = evaluate(ConnectionUtilizationCheck(), FakeQuerySession(handler))
    assert result.status == expected_status
    assert result.value_numeric == expected_value
    assert result.unit == "%"
    assert result.threshold_warning == 70.0
    assert result.threshold_critical == 85.0
    assert result.details["currentConnections"] == current
    assert result.details["maxConnections"] == max_connections
    assert result.details["formula"] == "(current_connections / max_connections) * 100"
    assert f"({current} of {max_connections} connections)" in result.actual_value


def test_connection_utilization_missing_max_connections_fails_safely() -> None:
    def handler(sql: str, params: Sequence[Any] | None) -> list[dict[str, Any]]:
        if "max_connections" in sql:
            return [{"current_connections": 10, "max_connections": None}]
        return default_rows(sql, params)

    result = evaluate(ConnectionUtilizationCheck(), FakeQuerySession(handler))
    assert result.status == "UNKNOWN"
    assert result.error_code == "query_failed"


def test_database_size_check_reports_logical_size() -> None:
    result = evaluate(DatabaseSizeCheck(), FakeQuerySession(default_rows))
    assert result.status == "HEALTHY"
    assert result.value_numeric == 1073741824.0
    assert result.unit == "bytes"
    assert result.actual_value == "core_banking \u00b7 1.0 GB (1073741824 bytes)"
    assert result.details["sizeBytes"] == 1073741824
    assert result.details["sizeHuman"] == "1.0 GB"
    assert "not host filesystem capacity" in result.details["note"]
    assert result.threshold_warning is None
    assert result.threshold_critical is None


def _long_query_row(duration_seconds: float, query_text: str) -> dict[str, Any]:
    return {
        "pid": 51234,
        "username": "app_user",
        "application_name": "core-banking-api",
        "client_address": "10.20.4.18",
        "query_start": datetime(2026, 12, 17, 10, 0, tzinfo=timezone.utc),
        "state": "active",
        "wait_event_type": "IO",
        "wait_event": "DataFileRead",
        "duration_seconds": duration_seconds,
        "query_text": query_text,
    }


def test_long_running_queries_healthy_when_none() -> None:
    result = evaluate(LongRunningQueryCheck(), FakeQuerySession(default_rows))
    assert result.status == "HEALTHY"
    assert result.actual_value == "No queries running longer than 60 s"
    assert result.details["queryCount"] == 0
    assert result.details["monitoringSessionExcluded"] is True
    assert result.details["literalsMasked"] is True


def test_long_running_queries_thresholds_and_masking() -> None:
    query = (
        "SELECT * FROM transfers WHERE account_id = '1234567890123456' "
        "AND amount > 5000 ORDER BY created_at DESC"
    )

    def handler_for(duration: float) -> Callable[[str, Sequence[Any] | None], list[dict[str, Any]]]:
        def handler(sql: str, params: Sequence[Any] | None) -> list[dict[str, Any]]:
            if "query_text" in sql:
                return [_long_query_row(duration, query)]
            return default_rows(sql, params)

        return handler

    healthy = evaluate(LongRunningQueryCheck(), FakeQuerySession(handler_for(60.0)))
    assert healthy.status == "HEALTHY"

    warning = evaluate(LongRunningQueryCheck(), FakeQuerySession(handler_for(87.5)))
    assert warning.status == "WARNING"
    assert warning.value_numeric == 87.5
    assert warning.threshold_warning == 60.0
    assert warning.threshold_critical == 300.0

    critical = evaluate(LongRunningQueryCheck(), FakeQuerySession(handler_for(412.4)))
    assert critical.status == "CRITICAL"
    assert critical.value_numeric == 412.4
    assert "1 query running longer than 60 s" in critical.actual_value
    assert "6m 52.4s" in critical.actual_value

    session = FakeQuerySession(handler_for(412.4))
    result = evaluate(LongRunningQueryCheck(), session)
    listed = result.details["queries"][0]
    assert listed["pid"] == 51234
    assert listed["username"] == "app_user"
    assert listed["applicationName"] == "core-banking-api"
    assert listed["clientAddress"] == "10.20.4.18"
    assert listed["state"] == "active"
    assert listed["waitEventType"] == "IO"
    assert listed["waitEvent"] == "DataFileRead"
    assert listed["queryStart"] == "2026-12-17T10:00:00+00:00"
    assert listed["durationSeconds"] == 412.4
    assert "1234567890123456" not in listed["queryPreview"]
    assert "5000" not in listed["queryPreview"]
    assert "'?'" in listed["queryPreview"]

    query_sql, query_params = next(
        (sql, params) for sql, params in session.calls if "query_text" in sql
    )
    assert "pid <> pg_backend_pid()" in query_sql
    assert "EXTRACT(EPOCH FROM (clock_timestamp() - query_start)) > %s" in query_sql
    assert query_params == (60.0, 20)


def test_long_running_queries_require_monitoring_privileges() -> None:
    session = FakeQuerySession(
        default_rows,
        privileges=MonitoringPrivileges(is_superuser=False, is_pg_monitor=False, is_pg_read_all_stats=False),
    )
    result = evaluate(LongRunningQueryCheck(), session)
    assert result.status == "UNKNOWN"
    assert result.error_code == "insufficient_privileges"
    assert result.actual_value == "Insufficient privileges"
    assert "pg_monitor" in (result.error_details or "")
    assert result.recommendation and "pg_monitor" in result.recommendation
    assert session.calls == []


def _blocking_row(blocking_duration: float, blocked_duration: float = 42.5) -> dict[str, Any]:
    return {
        "blocked_pid": 48213,
        "blocked_username": "app_user",
        "blocked_application_name": "core-banking-api",
        "blocked_client_address": "10.20.4.18",
        "blocked_state": "active",
        "wait_event_type": "Lock",
        "wait_event": "transactionid",
        "blocked_query_start": datetime(2026, 12, 17, 10, 0, tzinfo=timezone.utc),
        "blocked_query_text": "UPDATE accounts SET balance = balance - 500 WHERE account_id = '1234567890123456'",
        "blocking_pid": 48190,
        "blocking_username": "batch_user",
        "blocking_application_name": "nightly-batch",
        "blocking_state": "idle in transaction",
        "blocking_query_text": "SELECT * FROM accounts WHERE account_id = '9876543210987654' FOR UPDATE",
        "blocking_duration_seconds": blocking_duration,
        "blocked_duration_seconds": blocked_duration,
    }


def test_blocking_sessions_healthy_when_none() -> None:
    result = evaluate(BlockingSessionCheck(), FakeQuerySession(default_rows))
    assert result.status == "HEALTHY"
    assert result.actual_value == "No blocking sessions detected"
    assert result.details["blockingPairCount"] == 0


def test_blocking_sessions_warning_and_critical_thresholds() -> None:
    def handler_for(duration: float) -> Callable[[str, Sequence[Any] | None], list[dict[str, Any]]]:
        def handler(sql: str, params: Sequence[Any] | None) -> list[dict[str, Any]]:
            if "pg_blocking_pids" in sql:
                return [_blocking_row(duration)]
            return default_rows(sql, params)

        return handler

    warning = evaluate(BlockingSessionCheck(), FakeQuerySession(handler_for(95.0)))
    assert warning.status == "WARNING"
    assert warning.value_numeric == 95.0
    assert warning.actual_value == "1 blocked session across 1 blocking pair (longest block 1m 35.0s)"
    assert warning.details["blockedSessionCount"] == 1
    assert warning.details["maxBlockingDurationSeconds"] == 95.0

    critical = evaluate(BlockingSessionCheck(), FakeQuerySession(handler_for(301.0)))
    assert critical.status == "CRITICAL"

    session = FakeQuerySession(handler_for(95.0))
    result = evaluate(BlockingSessionCheck(), session)
    entry = result.details["sessions"][0]
    assert entry["blockedPid"] == 48213
    assert entry["blockingPid"] == 48190
    assert entry["username"] == "app_user"
    assert entry["blockingUsername"] == "batch_user"
    assert entry["waitEventType"] == "Lock"
    assert entry["waitEvent"] == "transactionid"
    assert entry["blockingDurationSeconds"] == 95.0
    assert entry["blockedDurationSeconds"] == 42.5
    assert "1234567890123456" not in entry["blockedQueryPreview"]
    assert "9876543210987654" not in entry["blockingQueryPreview"]

    blocking_sql, params = next((sql, p) for sql, p in session.calls if "pg_blocking_pids" in sql)
    assert "pg_backend_pid()" in blocking_sql
    assert params == (50,)


def test_blocking_sessions_require_monitoring_privileges() -> None:
    session = FakeQuerySession(
        default_rows,
        privileges=MonitoringPrivileges(is_superuser=False, is_pg_monitor=False, is_pg_read_all_stats=False),
    )
    result = evaluate(BlockingSessionCheck(), session)
    assert result.status == "UNKNOWN"
    assert result.error_code == "insufficient_privileges"
    assert session.calls == []


def _replica_row(write_lag: float = 0.05, flush_lag: float = 0.08, replay_lag: float = 0.21) -> dict[str, Any]:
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
        "backend_start": datetime(2026, 12, 8, tzinfo=timezone.utc),
        "reply_time": datetime(2026, 12, 17, 10, 0, tzinfo=timezone.utc),
    }


def _slot_row(
    slot_name: str = "core_banking_replica_1",
    *,
    active: bool = True,
    wal_status: str = "reserved",
    retained_wal_bytes: int | None = 8_388_608,
) -> dict[str, Any]:
    return {
        "slot_name": slot_name,
        "slot_type": "physical",
        "active": active,
        "plugin": None,
        "database": None,
        "restart_lsn": "5A/8E000000",
        "wal_status": wal_status,
        "safe_wal_size": None,
        "retained_wal_bytes": retained_wal_bytes,
    }


def _replication_handler(
    replicas: list[dict[str, Any]],
    slots: list[dict[str, Any]],
) -> Callable[[str, Sequence[Any] | None], list[dict[str, Any]]]:
    def handler(sql: str, params: Sequence[Any] | None) -> list[dict[str, Any]]:
        normalized = " ".join(sql.split())
        if "pg_stat_replication" in normalized:
            return replicas
        if "pg_replication_slots" in normalized:
            return slots
        return default_rows(sql, params)

    return handler


def test_replication_not_applicable_when_not_configured() -> None:
    result = evaluate(ReplicationHealthCheck(), FakeQuerySession(default_rows))
    assert result.status == "NOT_APPLICABLE"
    assert "Not applicable" in result.actual_value
    assert result.details["replicationConnectionCount"] == 0
    assert result.details["slotCount"] == 0
    assert result.error_code is None


def test_replication_healthy_replica_and_slot() -> None:
    session = FakeQuerySession(_replication_handler([_replica_row()], [_slot_row()]))
    result = evaluate(ReplicationHealthCheck(), session)
    assert result.status == "HEALTHY"
    assert result.value_numeric == 0.21
    assert result.unit == "seconds"
    assert result.threshold_warning == 30.0
    assert result.threshold_critical == 120.0
    assert result.details["replicationConnectionCount"] == 1
    assert result.details["slotCount"] == 1
    assert result.details["replicas"][0]["state"] == "streaming"
    assert result.details["replicas"][0]["syncState"] == "async"
    assert result.details["replicas"][0]["writeLagSeconds"] == 0.05
    assert result.details["replicas"][0]["flushLagSeconds"] == 0.08
    assert result.details["replicas"][0]["replayLagSeconds"] == 0.21
    assert result.details["slots"][0]["slotName"] == "core_banking_replica_1"
    assert result.details["slots"][0]["active"] is True
    assert result.details["slots"][0]["walStatus"] == "reserved"
    assert result.details["slots"][0]["retainedWalBytes"] == 8_388_608
    assert result.details["inactiveSlots"] == []
    assert result.details["lostWalSlots"] == []


def test_replication_detects_inactive_slot() -> None:
    slots = [
        _slot_row(),
        _slot_row(
            "reporting_archive_slot",
            active=False,
            wal_status="extended",
            retained_wal_bytes=1_288_490_189,
        ),
    ]
    result = evaluate(
        ReplicationHealthCheck(),
        FakeQuerySession(_replication_handler([_replica_row()], slots)),
    )
    assert result.status == "WARNING"
    assert result.details["inactiveSlots"] == ["reporting_archive_slot"]
    assert result.details["lostWalSlots"] == []
    assert any("inactive" in issue for issue in result.details["issues"]["warning"])
    assert any("retains" in issue for issue in result.details["issues"]["warning"])


def test_replication_detects_lost_wal_as_critical() -> None:
    result = evaluate(
        ReplicationHealthCheck(),
        FakeQuerySession(
            _replication_handler([_replica_row()], [_slot_row(wal_status="lost", retained_wal_bytes=0)])
        ),
    )
    assert result.status == "CRITICAL"
    assert result.details["lostWalSlots"] == ["core_banking_replica_1"]
    assert any("lost" in issue for issue in result.details["issues"]["critical"])


def test_replication_detects_excessive_retained_wal_as_critical() -> None:
    result = evaluate(
        ReplicationHealthCheck(),
        FakeQuerySession(
            _replication_handler([_replica_row()], [_slot_row(retained_wal_bytes=6 * 1024**3)])
        ),
    )
    assert result.status == "CRITICAL"
    assert result.details["maxRetainedWalBytes"] == 6 * 1024**3
    assert any("retains" in issue for issue in result.details["issues"]["critical"])


def test_replication_detects_lag_thresholds() -> None:
    warning = evaluate(
        ReplicationHealthCheck(),
        FakeQuerySession(_replication_handler([_replica_row(1.0, 1.0, 45.0)], [_slot_row()])),
    )
    assert warning.status == "WARNING"
    assert warning.details["maxLagSeconds"] == 45.0

    critical = evaluate(
        ReplicationHealthCheck(),
        FakeQuerySession(_replication_handler([_replica_row(2.1, 2.2, 185.4)], [_slot_row()])),
    )
    assert critical.status == "CRITICAL"
    assert critical.details["maxLagSeconds"] == 185.4


def test_replication_detects_non_streaming_replica_and_unreserved_slot() -> None:
    replica = _replica_row()
    replica["state"] = "catchup"
    result = evaluate(
        ReplicationHealthCheck(),
        FakeQuerySession(
            _replication_handler([replica], [_slot_row(wal_status="unreserved", retained_wal_bytes=0)])
        ),
    )
    assert result.status == "WARNING"
    assert result.details["unreservedWalSlots"] == ["core_banking_replica_1"]
    assert result.details["issues"]["warning"]


def test_replication_requires_monitoring_privileges() -> None:
    session = FakeQuerySession(
        default_rows,
        privileges=MonitoringPrivileges(is_superuser=False, is_pg_monitor=False, is_pg_read_all_stats=False),
    )
    result = evaluate(ReplicationHealthCheck(), session)
    assert result.status == "UNKNOWN"
    assert result.error_code == "insufficient_privileges"
    assert session.calls == []


def test_database_activity_check_reports_counters() -> None:
    result = evaluate(DatabaseActivityCheck(), FakeQuerySession(default_rows))
    assert result.status == "HEALTHY"
    assert result.value_numeric == 3.0
    assert result.unit == "sessions"
    assert result.actual_value == (
        "core_banking: 3 active sessions \u00b7 100 committed \u00b7 1 rolled back \u00b7 0 deadlocks"
    )
    assert result.details["activeSessions"] == 3
    assert result.details["committedTransactions"] == 100
    assert result.details["rolledBackTransactions"] == 1
    assert result.details["deadlocks"] == 0
    assert result.details["deadlocksAvailable"] is True


def test_database_activity_falls_back_when_deadlocks_column_missing() -> None:
    def handler(sql: str, _params: Sequence[Any] | None = None) -> list[dict[str, Any]]:
        normalized = " ".join(sql.split())
        if "pg_stat_database" in normalized:
            if "s.deadlocks" in normalized:
                raise FakePgError('column s.deadlocks does not exist', sqlstate="42703")
            return [
                {
                    "database_name": "core_banking",
                    "active_sessions": 2,
                    "committed_transactions": 50,
                    "rolled_back_transactions": 5,
                    "blocks_read": 1,
                    "blocks_hit": 2,
                    "stats_reset": None,
                }
            ]
        return default_rows(sql)

    result = evaluate(DatabaseActivityCheck(), FakeQuerySession(handler))
    assert result.status == "HEALTHY"
    assert result.details["deadlocksAvailable"] is False
    assert result.details["deadlocks"] is None
    assert result.actual_value.endswith("deadlocks unavailable")


# ---------------------------------------------------------------------------
# Engine orchestration
# ---------------------------------------------------------------------------


class FakeAdapter:
    simulated = False

    def __init__(
        self,
        session: FakeQuerySession | None = None,
        *,
        connect_exc: Exception | None = None,
        classify: tuple[str, str] = ("connection_refused", "The target host refused the connection."),
    ) -> None:
        self._session = session
        self._connect_exc = connect_exc
        self._classify = classify
        self.connect_calls = 0

    async def connect(self) -> FakeQuerySession:
        self.connect_calls += 1
        if self._connect_exc is not None:
            raise self._connect_exc
        assert self._session is not None
        return self._session

    def classify_connect_error(self, exc: Exception) -> tuple[str, str]:
        return self._classify


def _use_adapter(monkeypatch: pytest.MonkeyPatch, adapter: FakeAdapter) -> None:
    monkeypatch.setattr(
        "app.health.engine.PostgresHealthAdapter",
        lambda profile, **kwargs: adapter,
    )


def test_engine_runs_all_checks_and_isolates_check_errors(monkeypatch: pytest.MonkeyPatch) -> None:
    def handler(sql: str, params: Sequence[Any] | None) -> list[dict[str, Any]]:
        normalized = " ".join(sql.split())
        if "AS query_text" in normalized:
            raise FakePgError("canceling statement due to statement timeout", sqlstate="57014")
        return default_rows(sql, params)

    session = FakeQuerySession(handler)
    _use_adapter(monkeypatch, FakeAdapter(session))
    settings = make_settings(health_check_statement_timeout_ms=2500)
    outcome = run(HealthCheckEngine(settings).run(make_profile(), password="pw"))

    assert [result.key for result in outcome.results] == [check.key for check in ALL_CHECKS]
    statuses = {result.key: result.status for result in outcome.results}
    assert statuses["connectivity"] == "HEALTHY"
    assert statuses["connection_utilization"] == "HEALTHY"
    assert statuses["database_size"] == "HEALTHY"
    assert statuses["long_running_queries"] == "UNKNOWN"
    assert statuses["blocking_sessions"] == "HEALTHY"
    assert statuses["replication_health"] == "NOT_APPLICABLE"
    assert statuses["database_activity"] == "HEALTHY"
    assert outcome.overall_status == "UNKNOWN"
    assert outcome.summary["healthy"] == 5
    assert outcome.summary["notApplicable"] == 1
    assert outcome.summary["unknown"] == 1
    assert outcome.summary["critical"] == 0

    failed = next(result for result in outcome.results if result.key == "long_running_queries")
    assert failed.error_code == "statement_timeout"
    assert "2500 ms" in (failed.error_details or "")
    assert failed.recommendation and "HEALTH_CHECK_STATEMENT_TIMEOUT_MS" in failed.recommendation

    assert session.closed is True
    for result in outcome.results:
        assert result.name and result.category
        assert result.description and result.recommendation and result.expected_threshold
        assert result.executed_at.tzinfo is not None
        assert result.duration_ms >= 1
        assert result.details.get("simulated") is None


def test_engine_connection_failure_isolated_and_marks_remaining_not_evaluated(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    adapter = FakeAdapter(connect_exc=RuntimeError("connection refused"))
    _use_adapter(monkeypatch, adapter)
    outcome = run(HealthCheckEngine(make_settings()).run(make_profile(), password="pw"))

    assert adapter.connect_calls == 1
    assert outcome.overall_status == "CRITICAL"
    by_key = {result.key: result for result in outcome.results}
    connectivity = by_key["connectivity"]
    assert connectivity.status == "CRITICAL"
    assert connectivity.actual_value == "Unavailable"
    assert connectivity.error_code == "connection_refused"
    assert "refused" in (connectivity.error_details or "")
    for key, result in by_key.items():
        if key == "connectivity":
            continue
        assert result.status == "UNKNOWN"
        assert result.actual_value == "Not evaluated"
        assert result.error_code == "not_evaluated"
        assert "connectivity check failed" in (result.error_details or "")
        assert result.duration_ms == 0
    assert outcome.summary == {
        "healthy": 0,
        "warning": 0,
        "critical": 1,
        "unknown": 6,
        "notApplicable": 0,
        "total": 7,
        "checksNeedingAttention": 1,
    }


def test_engine_preflight_credential_error_is_unknown_not_database_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    adapter = FakeAdapter()
    _use_adapter(monkeypatch, adapter)
    outcome = run(
        HealthCheckEngine(make_settings()).run(
            make_profile(),
            preflight_error=("credential_unavailable", "The stored password cannot be decrypted."),
        )
    )
    assert adapter.connect_calls == 0
    assert outcome.overall_status == "UNKNOWN"
    connectivity = outcome.results[0]
    assert connectivity.key == "connectivity"
    assert connectivity.status == "UNKNOWN"
    assert connectivity.error_code == "credential_unavailable"
    assert all(result.status in {"UNKNOWN"} for result in outcome.results)
    assert all(result.error_code == "not_evaluated" for result in outcome.results[1:])


@pytest.mark.parametrize(
    ("scenario", "expected_overall", "expected_checks"),
    [
        (
            "healthy",
            "HEALTHY",
            {"connectivity": "HEALTHY", "replication_health": "HEALTHY", "blocking_sessions": "HEALTHY"},
        ),
        (
            "high_connection_utilization",
            "WARNING",
            {"connection_utilization": "WARNING", "replication_health": "HEALTHY"},
        ),
        (
            "long_running_queries",
            "CRITICAL",
            {"long_running_queries": "CRITICAL", "blocking_sessions": "HEALTHY"},
        ),
        (
            "blocking_sessions",
            "WARNING",
            {"blocking_sessions": "WARNING", "long_running_queries": "HEALTHY"},
        ),
        (
            "high_database_size",
            "HEALTHY",
            {"database_size": "HEALTHY", "connection_utilization": "HEALTHY"},
        ),
        (
            "replication_lag",
            "CRITICAL",
            {"replication_health": "CRITICAL", "connectivity": "HEALTHY"},
        ),
        (
            "inactive_replication_slots",
            "WARNING",
            {"replication_health": "WARNING", "connectivity": "HEALTHY"},
        ),
        (
            "unreachable",
            "CRITICAL",
            {"connectivity": "CRITICAL", "database_activity": "UNKNOWN"},
        ),
        (
            "insufficient_privileges",
            "UNKNOWN",
            {"connectivity": "UNKNOWN", "long_running_queries": "UNKNOWN"},
        ),
    ],
)
def test_mock_profiles_return_deterministic_simulated_scenarios(
    scenario: str, expected_overall: str, expected_checks: dict[str, str]
) -> None:
    profile = make_profile(
        name=f"mock-{scenario}",
        host=f"mock-{scenario}.demo.internal",
        data_source="mock",
        scenario_key=scenario,
    )
    outcome = run(HealthCheckEngine(make_settings()).run(profile))
    assert outcome.overall_status == expected_overall
    by_key = {result.key: result for result in outcome.results}
    for key, expected_status in expected_checks.items():
        assert by_key[key].status == expected_status, (scenario, key, by_key[key].status)
    assert len({result.key for result in outcome.results}) == 7
    for result in outcome.results:
        assert result.executed_at.tzinfo is not None
        assert result.duration_ms >= 0
        assert result.details.get("simulated") is True

    if scenario == "long_running_queries":
        previews = [query["queryPreview"] for query in by_key["long_running_queries"].details["queries"]]
        assert all("1234567890123456" not in preview and "ops.user@example.internal" not in preview for preview in previews)
    if scenario == "unreachable":
        assert by_key["connectivity"].error_code == "connection_timeout"
        assert by_key["database_activity"].error_code == "not_evaluated"
    if scenario == "insufficient_privileges":
        assert by_key["connectivity"].error_code == "insufficient_privileges"
        assert by_key["database_activity"].actual_value == "Not evaluated"
    if scenario == "inactive_replication_slots":
        assert by_key["replication_health"].details["inactiveSlots"] == ["reporting_archive_slot"]
    if scenario == "replication_lag":
        assert by_key["replication_health"].details["maxLagSeconds"] == 185.4
    if scenario == "high_connection_utilization":
        assert by_key["connection_utilization"].value_numeric == 78.0
