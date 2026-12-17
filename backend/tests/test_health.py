from __future__ import annotations

from fastapi.testclient import TestClient


def test_health_reports_api_and_database_connected(client: TestClient) -> None:
    response = client.get("/api/health")

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["service"] == "DB Sentinel API"
    assert body["database"] == {"status": "connected"}
    # The default test configuration runs with DEMO_MODE=false (live inventory only).
    assert body["mockMode"] is False
    assert body["dataSource"] == "live"
    assert body["environment"] in {"development", "test", "staging", "production"}
    assert body["timestamp"].endswith("Z") or "+00:00" in body["timestamp"]
    assert response.headers["X-Request-ID"]


def test_request_id_is_echoed_when_valid(client: TestClient) -> None:
    response = client.get("/api/health", headers={"X-Request-ID": "smoke-test-123"})

    assert response.headers["X-Request-ID"] == "smoke-test-123"


def test_request_id_is_replaced_when_invalid(client: TestClient) -> None:
    response = client.get("/api/health", headers={"X-Request-ID": "bad id with spaces"})

    assert response.headers["X-Request-ID"] != "bad id with spaces"
    assert len(response.headers["X-Request-ID"]) == 32


def test_overview_returns_real_empty_state_shape(client: TestClient) -> None:
    response = client.get("/api/overview")

    assert response.status_code == 200
    body = response.json()
    assert body["mockMode"] is False
    assert body["dataSource"] == "live"
    assert body["generatedAt"]
    assert body["attention"] == []
    assert body["recentChecks"] == []

    summary = body["summary"]
    assert summary["totalDatabases"] == 0
    assert summary["enabledDatabases"] == 0
    assert summary["pausedDatabases"] == 0
    for key in ("healthy", "warning", "critical", "unknown", "notApplicable"):
        assert summary[key] == 0
