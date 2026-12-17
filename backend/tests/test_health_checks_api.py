from __future__ import annotations

import asyncio
import time
import uuid
from collections.abc import Callable
from types import SimpleNamespace

import psycopg
import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient

from app.adapters.postgresql import PostgresHealthAdapter
from app.core.config import Settings
from app.health.errors import classify_health_query_error
from tests.test_databases import connection_target, live_payload, policy_env

ClientFactory = Callable[..., TestClient]

CHECK_KEYS = [
    "connectivity",
    "connection_utilization",
    "database_size",
    "long_running_queries",
    "blocking_sessions",
    "replication_health",
    "database_activity",
]
RESULT_FIELDS = {
    "id",
    "key",
    "name",
    "category",
    "status",
    "actualValue",
    "valueNumeric",
    "unit",
    "expectedThreshold",
    "thresholdWarning",
    "thresholdCritical",
    "description",
    "recommendation",
    "errorCode",
    "errorDetails",
    "executedAt",
    "durationMs",
    "details",
    "displayOrder",
}


def _new_key() -> str:
    return Fernet.generate_key().decode()


def _live_profile_payload(**overrides: object) -> dict[str, object]:
    target = connection_target()
    payload = live_payload(
        name="live-health-target",
        environment="development",
        host=str(target["host"]),
        port=int(target["port"]),
        databaseName=str(target["database"]),
        username=str(target["username"]),
        password="Health-Check-Test-Password-123",
        tlsMode="prefer",
    )
    payload.update(overrides)
    return payload


def _fetch_health_rows() -> tuple[list[tuple[object, ...]], list[tuple[object, ...]]]:
    target = connection_target()
    with psycopg.connect(
        host=str(target["host"]),
        port=int(target["port"]),
        user=str(target["username"]),
        password=str(target["password"]),
        dbname=str(target["database"]),
    ) as connection:
        runs = connection.execute(
            """
            SELECT trigger_type, execution_status, overall_status, data_source, scenario_key,
                   summary, error_code, error_message, started_at, finished_at, duration_ms
            FROM health_check_runs
            ORDER BY created_at
            """
        ).fetchall()
        results = connection.execute(
            """
            SELECT metric_key, category, label, status, value_text, reason_code, reason_message,
                   description, recommendation, expected_threshold, executed_at, duration_ms,
                   display_order, details
            FROM health_check_results
            ORDER BY display_order
            """
        ).fetchall()
    return runs, results


def _assert_result_shape(run: dict[str, object]) -> None:
    results = run["results"]
    assert isinstance(results, list) and len(results) == 7
    assert [result["key"] for result in results] == CHECK_KEYS
    assert [result["displayOrder"] for result in results] == [10, 20, 30, 40, 50, 60, 70]
    for result in results:
        assert RESULT_FIELDS <= set(result.keys())
        assert result["id"]
        assert result["name"] and result["category"]
        assert result["status"] in {"HEALTHY", "WARNING", "CRITICAL", "UNKNOWN", "NOT_APPLICABLE"}
        assert isinstance(result["actualValue"], str) and result["actualValue"]
        assert result["expectedThreshold"]
        assert result["description"]
        assert result["recommendation"]
        assert result["executedAt"]
        assert isinstance(result["durationMs"], int) and result["durationMs"] >= 0
        assert isinstance(result["details"], dict)


def test_live_manual_health_check_runs_all_checks_and_persists_results(
    client_factory: ClientFactory, capsys: pytest.CaptureFixture[str]
) -> None:
    password = "Health-Check-Test-Password-123"
    env = {"DEMO_MODE": "false", "CREDENTIAL_ENCRYPTION_KEY": _new_key(), **policy_env()}
    with client_factory(**env) as client:
        created = client.post("/api/databases", json=_live_profile_payload(password=password))
        assert created.status_code == 201, created.text
        profile_id = created.json()["id"]

        response = client.post(f"/api/databases/{profile_id}/health-checks")
        assert response.status_code == 201, response.text
        run = response.json()

        assert password not in response.text
        assert uuid.UUID(run["id"])
        assert run["databaseId"] == profile_id
        assert run["databaseName"] == "live-health-target"
        assert run["triggerType"] == "manual"
        assert run["executionStatus"] == "SUCCEEDED"
        assert run["overallStatus"] == "HEALTHY"
        assert run["dataSource"] == "live"
        assert run["simulated"] is False
        assert run["scenarioKey"] is None
        assert run["errorCode"] is None and run["errorMessage"] is None
        assert run["queuedAt"] and run["startedAt"] and run["finishedAt"] and run["createdAt"]
        assert run["durationMs"] >= 1
        assert run["summary"] == {
            "healthy": 6,
            "warning": 0,
            "critical": 0,
            "unknown": 0,
            "notApplicable": 1,
            "total": 7,
            "checksNeedingAttention": 0,
        }
        _assert_result_shape(run)

        by_key = {result["key"]: result for result in run["results"]}
        connectivity = by_key["connectivity"]
        assert connectivity["status"] == "HEALTHY"
        assert connectivity["actualValue"].startswith("Available \u00b7 ")
        assert "PostgreSQL" in connectivity["actualValue"]
        assert connectivity["unit"] == "ms"
        assert connectivity["details"]["available"] is True
        assert connectivity["details"]["serverVersion"]
        assert connectivity["details"]["versionString"]
        assert connectivity["details"]["serverIdentity"]["username"] == connection_target()["username"]
        assert connectivity["errorCode"] is None and connectivity["errorDetails"] is None

        utilization = by_key["connection_utilization"]
        assert utilization["status"] == "HEALTHY"
        assert utilization["unit"] == "%"
        assert utilization["thresholdWarning"] == 70.0
        assert utilization["thresholdCritical"] == 85.0
        assert utilization["details"]["maxConnections"] >= 1
        assert "% (" in utilization["actualValue"] and "connections)" in utilization["actualValue"]

        size = by_key["database_size"]
        assert size["status"] == "HEALTHY"
        assert size["unit"] == "bytes"
        assert size["valueNumeric"] > 0
        assert size["details"]["sizeBytes"] == int(size["valueNumeric"])
        assert "not host filesystem capacity" in size["details"]["note"]

        long_queries = by_key["long_running_queries"]
        assert long_queries["status"] == "HEALTHY"
        assert long_queries["details"]["monitoringSessionExcluded"] is True
        assert long_queries["details"]["literalsMasked"] is True
        assert long_queries["details"]["queryCount"] == 0

        blocking = by_key["blocking_sessions"]
        assert blocking["status"] == "HEALTHY"
        assert blocking["details"]["blockingPairCount"] == 0

        replication = by_key["replication_health"]
        assert replication["status"] == "NOT_APPLICABLE"
        assert replication["details"]["replicationConnectionCount"] == 0
        assert replication["details"]["slotCount"] == 0

        activity = by_key["database_activity"]
        assert activity["status"] == "HEALTHY"
        assert activity["details"]["databaseName"] == str(connection_target()["database"])
        assert activity["details"]["activeSessions"] >= 1
        assert activity["details"]["deadlocksAvailable"] is True
        assert activity["details"]["deadlocks"] == 0

        detail = client.get(f"/api/databases/{profile_id}").json()
        assert detail["lastStatus"] == "HEALTHY"
        assert detail["lastCheckedAt"] is not None
        assert detail["connectionStatus"] == "CONNECTED"
        assert detail["lastServerVersion"] and "PostgreSQL" in detail["lastServerVersion"]
        assert detail["lastConnectionLatencyMs"] == connectivity["details"]["latencyMs"]
        assert detail["lastConnectionErrorCode"] is None
        assert detail["lastConnectionErrorMessage"] is None

        runs, results = _fetch_health_rows()
        assert len(runs) == 1
        trigger_type, execution_status, overall_status, data_source, scenario_key, summary, error_code, error_message, started_at, finished_at, duration_ms = runs[0]
        assert trigger_type == "manual"
        assert execution_status == "SUCCEEDED"
        assert overall_status == "HEALTHY"
        assert data_source == "live"
        assert scenario_key is None
        assert summary["total"] == 7 and summary["healthy"] == 6 and summary["notApplicable"] == 1
        assert error_code is None and error_message is None
        assert started_at is not None and finished_at is not None and duration_ms >= 1
        assert len(results) == 7
        assert [row[0] for row in results] == CHECK_KEYS
        for row in results:
            assert row[3] in {"HEALTHY", "NOT_APPLICABLE"}
            assert row[5] is None and row[6] is None
            assert row[7] and row[8] and row[9]

        listing = client.get(f"/api/databases/{profile_id}/health-checks")
        assert listing.status_code == 200, listing.text
        body = listing.json()
        assert body["total"] == 1
        assert body["items"][0]["id"] == run["id"]
        assert body["items"][0]["results"][0]["key"] == "connectivity"

        fetched = client.get(f"/api/databases/{profile_id}/health-checks/{run['id']}")
        assert fetched.status_code == 200, fetched.text
        assert fetched.json()["id"] == run["id"]
        assert fetched.json()["summary"] == run["summary"]

        missing_run = client.get(f"/api/databases/{profile_id}/health-checks/{uuid.uuid4()}")
        assert missing_run.status_code == 404
        assert missing_run.json()["code"] == "health_check_not_found"

        assert client.post(f"/api/databases/{uuid.uuid4()}/health-checks").status_code == 404
        assert client.get(f"/api/databases/{uuid.uuid4()}/health-checks").status_code == 404

        captured = capsys.readouterr()
        assert password not in captured.out
        assert password not in captured.err


def test_repeated_runs_are_listed_newest_first(client_factory: ClientFactory) -> None:
    env = {"DEMO_MODE": "false", "CREDENTIAL_ENCRYPTION_KEY": _new_key(), **policy_env()}
    with client_factory(**env) as client:
        created = client.post("/api/databases", json=_live_profile_payload())
        assert created.status_code == 201, created.text
        profile_id = created.json()["id"]

        first = client.post(f"/api/databases/{profile_id}/health-checks")
        second = client.post(f"/api/databases/{profile_id}/health-checks")
        assert first.status_code == 201 and second.status_code == 201
        assert first.json()["id"] != second.json()["id"]

        listing = client.get(f"/api/databases/{profile_id}/health-checks", params={"limit": 1}).json()
        assert listing["total"] == 1
        assert listing["items"][0]["id"] == second.json()["id"]

        full = client.get(f"/api/databases/{profile_id}/health-checks").json()
        assert [item["id"] for item in full["items"]] == [second.json()["id"], first.json()["id"]]

        assert client.get(
            f"/api/databases/{profile_id}/health-checks", params={"limit": 0}
        ).status_code == 422


def test_live_unreachable_target_is_critical_and_others_not_evaluated(
    client_factory: ClientFactory,
) -> None:
    env = {
        "DEMO_MODE": "false",
        "CREDENTIAL_ENCRYPTION_KEY": _new_key(),
        "ALLOWED_DATABASE_HOSTS": "127.0.0.1,localhost",
        "ALLOWED_DATABASE_PORTS": "59999,5432",
        "CONNECTION_TIMEOUT_SECONDS": "1",
    }
    with client_factory(**env) as client:
        created = client.post(
            "/api/databases",
            json=_live_profile_payload(
                name="unreachable-live",
                host="127.0.0.1",
                port=59999,
                databaseName="core_banking",
                username="sentinel_ro",
            ),
        )
        assert created.status_code == 201, created.text
        profile_id = created.json()["id"]

        response = client.post(f"/api/databases/{profile_id}/health-checks")
        assert response.status_code == 201, response.text
        run = response.json()
        assert run["overallStatus"] == "CRITICAL"
        assert run["dataSource"] == "live"
        assert run["simulated"] is False
        assert run["summary"]["critical"] == 1
        assert run["summary"]["unknown"] == 6
        _assert_result_shape(run)

        by_key = {result["key"]: result for result in run["results"]}
        connectivity = by_key["connectivity"]
        assert connectivity["status"] == "CRITICAL"
        assert connectivity["actualValue"] == "Unavailable"
        assert connectivity["errorCode"] in {"connection_refused", "connection_failed"}
        assert connectivity["errorDetails"]
        for key in CHECK_KEYS[1:]:
            result = by_key[key]
            assert result["status"] == "UNKNOWN"
            assert result["actualValue"] == "Not evaluated"
            assert result["errorCode"] == "not_evaluated"
            assert "connectivity check failed" in result["errorDetails"]
            assert result["durationMs"] == 0

        detail = client.get(f"/api/databases/{profile_id}").json()
        assert detail["connectionStatus"] == "FAILED"
        assert detail["lastStatus"] == "CRITICAL"
        assert detail["lastConnectionErrorCode"] == connectivity["errorCode"]
        assert detail["lastConnectionErrorMessage"] == connectivity["errorDetails"]
        assert detail["lastServerVersion"] is None


def test_policy_is_rechecked_before_running_health_check(client_factory: ClientFactory) -> None:
    create_env = {
        "DEMO_MODE": "false",
        "CREDENTIAL_ENCRYPTION_KEY": _new_key(),
        "ALLOWED_DATABASE_HOSTS": "127.0.0.1,127.0.0.2,localhost",
        "ALLOWED_DATABASE_PORTS": "5432,55432",
    }
    with client_factory(**create_env) as client:
        created = client.post(
            "/api/databases",
            json=_live_profile_payload(
                name="policy-target",
                host="127.0.0.2",
                port=5432,
                databaseName="policy_db",
                username="policy_user",
            ),
        )
        assert created.status_code == 201, created.text
        profile_id = created.json()["id"]

    restricted_env = {
        "DEMO_MODE": "false",
        "CREDENTIAL_ENCRYPTION_KEY": _new_key(),
        "ALLOWED_DATABASE_HOSTS": "127.0.0.1,localhost",
        "ALLOWED_DATABASE_PORTS": "5432",
    }
    with client_factory(**restricted_env) as client:
        response = client.post(f"/api/databases/{profile_id}/health-checks")
        assert response.status_code == 403, response.text
        assert response.json()["code"] == "destination_not_allowed"
        assert client.get(f"/api/databases/{profile_id}/health-checks").json()["total"] == 0
    runs, results = _fetch_health_rows()
    assert runs == [] and results == []


def test_restricted_role_returns_unknown_with_clear_explanation_not_database_failure(
    client_factory: ClientFactory,
) -> None:
    target = connection_target()
    role_name = "sentinel_limited_monitor"
    role_password = "Limited-Monitor-Password-1"
    with psycopg.connect(
        host=str(target["host"]),
        port=int(target["port"]),
        user=str(target["username"]),
        password=str(target["password"]),
        dbname=str(target["database"]),
        autocommit=True,
    ) as connection:
        connection.execute(f'DROP ROLE IF EXISTS "{role_name}"')
        connection.execute(
            f'CREATE ROLE "{role_name}" LOGIN PASSWORD \'{role_password}\''
        )

    try:
        env = {"DEMO_MODE": "false", "CREDENTIAL_ENCRYPTION_KEY": _new_key(), **policy_env()}
        with client_factory(**env) as client:
            created = client.post(
                "/api/databases",
                json=_live_profile_payload(
                    name="restricted-monitor",
                    username=role_name,
                    password=role_password,
                ),
            )
            assert created.status_code == 201, created.text
            profile_id = created.json()["id"]

            response = client.post(f"/api/databases/{profile_id}/health-checks")
            assert response.status_code == 201, response.text
            run = response.json()
            assert run["executionStatus"] == "SUCCEEDED"
            assert run["overallStatus"] == "UNKNOWN"
            _assert_result_shape(run)

            by_key = {result["key"]: result for result in run["results"]}
            assert by_key["connectivity"]["status"] == "HEALTHY"
            assert by_key["connection_utilization"]["status"] == "HEALTHY"
            assert by_key["database_size"]["status"] == "HEALTHY"
            for key in ("long_running_queries", "blocking_sessions", "replication_health"):
                result = by_key[key]
                assert result["status"] == "UNKNOWN", (key, result["status"])
                assert result["actualValue"] == "Insufficient privileges"
                assert result["errorCode"] == "insufficient_privileges"
                assert "pg_monitor" in result["errorDetails"]
                assert "pg_monitor" in result["recommendation"]
            assert all(
                by_key[key]["status"] != "CRITICAL" for key in CHECK_KEYS
            ), "missing privileges must never be reported as a database failure"

            detail = client.get(f"/api/databases/{profile_id}").json()
            assert detail["connectionStatus"] == "CONNECTED"
            assert detail["lastStatus"] == "UNKNOWN"
            assert detail["lastConnectionErrorCode"] is None
    finally:
        with psycopg.connect(
            host=str(target["host"]),
            port=int(target["port"]),
            user=str(target["username"]),
            password=str(target["password"]),
            dbname=str(target["database"]),
            autocommit=True,
        ) as connection:
            connection.execute(f'DROP ROLE IF EXISTS "{role_name}"')


def test_live_adapter_enforces_statement_timeout_and_read_only_session() -> None:
    target = connection_target()
    profile = SimpleNamespace(
        host=str(target["host"]),
        port=int(target["port"]),
        database_name=str(target["database"]),
        username=str(target["username"]),
        tls_mode="prefer",
    )

    async def scenario() -> None:
        adapter = PostgresHealthAdapter(
            profile,  # type: ignore[arg-type]
            password=str(target["password"]),
            connect_timeout_seconds=3,
            statement_timeout_ms=150,
        )
        session = await adapter.connect()
        try:
            started = time.perf_counter()
            with pytest.raises(Exception) as excinfo:
                await session.fetch_one("SELECT pg_sleep(2)")
            elapsed = time.perf_counter() - started
            error_code, error_details = classify_health_query_error(
                excinfo.value, statement_timeout_ms=150
            )
            assert error_code == "statement_timeout"
            assert "150 ms" in error_details
            assert elapsed < 1.5

            assert await session.fetch_one("SELECT 1 AS ok") == {"ok": 1}
            privileges = await session.privileges()
            assert privileges.is_superuser is True
            assert privileges.can_view_all_sessions is True
        finally:
            await session.close()

    asyncio.run(scenario())


def test_demo_mode_manual_health_checks_use_simulated_scenarios(
    client_factory: ClientFactory,
) -> None:
    with client_factory(DEMO_MODE="true") as client:
        listing = client.get("/api/databases").json()
        by_name = {item["name"]: item["id"] for item in listing["items"]}

        healthy = client.post(f"/api/databases/{by_name['core-banking-prod']}/health-checks")
        assert healthy.status_code == 201, healthy.text
        run = healthy.json()
        assert run["dataSource"] == "mock"
        assert run["simulated"] is True
        assert run["scenarioKey"] == "healthy"
        assert run["overallStatus"] == "HEALTHY"
        assert run["summary"]["healthy"] == 7
        _assert_result_shape(run)
        for result in run["results"]:
            assert result["details"]["simulated"] is True
        by_key = {result["key"]: result for result in run["results"]}
        assert by_key["connectivity"]["actualValue"] == "Available \u00b7 18 ms \u00b7 PostgreSQL 16.4 (simulated)"
        assert by_key["replication_health"]["status"] == "HEALTHY"
        assert by_key["replication_health"]["details"]["replicationConnectionCount"] == 1
        assert by_key["database_size"]["details"]["sizeBytes"] == 13_314_000_000

        utilization = client.post(f"/api/databases/{by_name['payments-uat']}/health-checks")
        assert utilization.status_code == 201, utilization.text
        utilization_run = utilization.json()
        assert utilization_run["overallStatus"] == "WARNING"
        utilization_by_key = {result["key"]: result for result in utilization_run["results"]}
        assert utilization_by_key["connection_utilization"]["status"] == "WARNING"
        assert utilization_by_key["connection_utilization"]["valueNumeric"] == 78.0
        assert utilization_by_key["connection_utilization"]["actualValue"] == "78.00% (78 of 100 connections)"

        slots = client.post(f"/api/databases/{by_name['reporting-dev']}/health-checks")
        assert slots.status_code == 201, slots.text
        slots_run = slots.json()
        assert slots_run["overallStatus"] == "WARNING"
        slots_by_key = {result["key"]: result for result in slots_run["results"]}
        assert slots_by_key["replication_health"]["status"] == "WARNING"
        assert slots_by_key["replication_health"]["details"]["inactiveSlots"] == [
            "reporting_archive_slot"
        ]
        assert slots_by_key["replication_health"]["details"]["maxRetainedWalBytes"] == 1_288_490_189

        unreachable = client.post(f"/api/databases/{by_name['cards-prod']}/health-checks")
        assert unreachable.status_code == 201, unreachable.text
        unreachable_run = unreachable.json()
        assert unreachable_run["overallStatus"] == "CRITICAL"
        unreachable_by_key = {result["key"]: result for result in unreachable_run["results"]}
        assert unreachable_by_key["connectivity"]["status"] == "CRITICAL"
        assert unreachable_by_key["connectivity"]["errorCode"] == "connection_timeout"
        assert unreachable_by_key["database_activity"]["status"] == "UNKNOWN"
        assert unreachable_by_key["database_activity"]["errorCode"] == "not_evaluated"
        cards_detail = client.get(f"/api/databases/{by_name['cards-prod']}").json()
        assert cards_detail["connectionStatus"] == "FAILED"
        assert cards_detail["lastStatus"] == "CRITICAL"

        restricted = client.post(f"/api/databases/{by_name['analytics-uat']}/health-checks")
        assert restricted.status_code == 201, restricted.text
        restricted_run = restricted.json()
        assert restricted_run["overallStatus"] == "UNKNOWN"
        restricted_by_key = {result["key"]: result for result in restricted_run["results"]}
        assert restricted_by_key["connectivity"]["status"] == "UNKNOWN"
        assert restricted_by_key["connectivity"]["errorCode"] == "insufficient_privileges"
        assert restricted_by_key["long_running_queries"]["errorCode"] == "not_evaluated"
        analytics_detail = client.get(f"/api/databases/{by_name['analytics-uat']}").json()
        assert analytics_detail["lastStatus"] == "UNKNOWN"
        assert analytics_detail["lastConnectionErrorCode"] == "insufficient_privileges"

        disabled = client.post(f"/api/databases/{by_name['legacy-reports-dev']}/health-checks")
        assert disabled.status_code == 409, disabled.text
        assert disabled.json()["code"] == "database_disabled"

        history = client.get(f"/api/databases/{by_name['core-banking-prod']}/health-checks").json()
        assert history["total"] == 1 and history["items"][0]["simulated"] is True

        overview = client.get("/api/overview").json()
        assert overview["recentChecks"]
        assert all(check["triggerType"] == "manual" for check in overview["recentChecks"])


def test_mock_profile_health_checks_are_hidden_when_demo_mode_disabled(
    client_factory: ClientFactory,
) -> None:
    with client_factory(DEMO_MODE="true") as client:
        core_id = next(
            item["id"]
            for item in client.get("/api/databases").json()["items"]
            if item["name"] == "core-banking-prod"
        )
        assert client.post(f"/api/databases/{core_id}/health-checks").status_code == 201

    with client_factory(DEMO_MODE="false") as client:
        assert client.post(f"/api/databases/{core_id}/health-checks").status_code == 404
        assert client.get(f"/api/databases/{core_id}/health-checks").status_code == 404
        assert client.post(f"/api/databases/{core_id}/health-checks").json()["code"] == "database_not_found"
