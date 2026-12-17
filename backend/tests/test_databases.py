from __future__ import annotations

import json
import uuid
from collections.abc import Callable

import psycopg
import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient

from app.core.config import Settings

ClientFactory = Callable[..., TestClient]


def connection_target() -> dict[str, object]:
    url = Settings().sqlalchemy_url
    password = url.password
    if callable(password):
        password = password()
    return {
        "host": url.host or "127.0.0.1",
        "port": url.port or 5432,
        "database": url.database or "db_sentinel",
        "username": url.username or "sentinel",
        "password": password or "",
    }


def policy_env() -> dict[str, str]:
    target = connection_target()
    return {
        "ALLOWED_DATABASE_HOSTS": f"{target['host']},127.0.0.1,localhost",
        "ALLOWED_DATABASE_PORTS": f"{target['port']},5432",
        "CONNECTION_TIMEOUT_SECONDS": "3",
    }


def fetch_profile_row(profile_id: str) -> dict[str, object] | None:
    url = Settings().sqlalchemy_url
    password = url.password
    if callable(password):
        password = password()
    with psycopg.connect(
        host=url.host,
        port=url.port,
        user=url.username,
        password=password,
        dbname=url.database,
    ) as connection:
        row = connection.execute(
            """
            SELECT name, data_source, scenario_key, password_ciphertext, secret_reference,
                   connection_status, last_connection_checked_at, last_connection_latency_ms,
                   last_server_version, last_connection_error_code, last_connection_error_message,
                   archived_at
            FROM database_profiles
            WHERE id = %s
            """,
            (profile_id,),
        ).fetchone()
    if row is None:
        return None
    keys = (
        "name",
        "data_source",
        "scenario_key",
        "password_ciphertext",
        "secret_reference",
        "connection_status",
        "last_connection_checked_at",
        "last_connection_latency_ms",
        "last_server_version",
        "last_connection_error_code",
        "last_connection_error_message",
        "archived_at",
    )
    return dict(zip(keys, row, strict=True))


def live_payload(**overrides: object) -> dict[str, object]:
    payload: dict[str, object] = {
        "name": "core-banking-prod",
        "environment": "production",
        "host": "127.0.0.1",
        "port": 5432,
        "databaseName": "core_banking",
        "username": "sentinel_ro",
        "password": "S3cret!Passw0rd",
        "ownerTeam": "Core Banking Platform",
        "description": "Primary core banking PostgreSQL target",
        "tlsMode": "prefer",
        "isEnabled": True,
    }
    payload.update(overrides)
    return payload


def new_key() -> str:
    return Fernet.generate_key().decode()


def test_create_get_list_update_delete_live_profile(
    client_factory: ClientFactory, capsys: pytest.CaptureFixture[str]
) -> None:
    key = new_key()
    secret = "S3cret!Passw0rd"
    with client_factory(DEMO_MODE="false", CREDENTIAL_ENCRYPTION_KEY=key) as client:
        response = client.post("/api/databases", json=live_payload(password=secret))
        assert response.status_code == 201, response.text
        created = response.json()

        assert created["name"] == "core-banking-prod"
        assert created["environment"] == "production"
        assert created["host"] == "127.0.0.1"
        assert created["port"] == 5432
        assert created["databaseName"] == "core_banking"
        assert created["engine"] == "postgresql"
        assert created["dataSource"] == "live"
        assert created["isDemo"] is False
        assert created["isReadOnly"] is False
        assert created["hasPassword"] is True
        assert created["credentialType"] == "password"
        assert created["secretReference"] is None
        assert created["connectionStatus"] == "UNKNOWN"
        assert created["lastConnectionCheckedAt"] is None
        assert created["createdAt"] and created["updatedAt"]
        assert "password" not in created
        assert "passwordCiphertext" not in created
        assert secret not in response.text

        profile_id = created["id"]
        row = fetch_profile_row(profile_id)
        assert row is not None
        assert row["data_source"] == "live"
        assert row["scenario_key"] is None
        assert row["password_ciphertext"] is not None
        assert secret not in str(row["password_ciphertext"])
        assert Fernet(key.encode()).decrypt(str(row["password_ciphertext"]).encode()).decode() == secret

        detail = client.get(f"/api/databases/{profile_id}")
        assert detail.status_code == 200
        assert detail.json()["name"] == "core-banking-prod"
        assert secret not in detail.text

        listing = client.get("/api/databases")
        assert listing.status_code == 200
        body = listing.json()
        assert body["total"] == 1
        assert body["demoMode"] is False
        assert [item["id"] for item in body["items"]] == [profile_id]
        assert secret not in listing.text

        updated_response = client.put(
            f"/api/databases/{profile_id}",
            json={
                "name": "core-banking-primary",
                "ownerTeam": "Core Platform",
                "description": None,
                "isEnabled": False,
                "password": "N3w!Passw0rd-2",
            },
        )
        assert updated_response.status_code == 200, updated_response.text
        updated = updated_response.json()
        assert updated["name"] == "core-banking-primary"
        assert updated["ownerTeam"] == "Core Platform"
        assert updated["description"] is None
        assert updated["isEnabled"] is False
        assert updated["hasPassword"] is True
        assert updated["connectionStatus"] == "UNKNOWN"
        assert "N3w!Passw0rd-2" not in updated_response.text
        row = fetch_profile_row(profile_id)
        assert row is not None
        assert Fernet(key.encode()).decrypt(str(row["password_ciphertext"]).encode()).decode() == "N3w!Passw0rd-2"

        switched = client.put(
            f"/api/databases/{profile_id}",
            json={"secretReference": "env:CORE_BANKING_DB_PASSWORD"},
        )
        assert switched.status_code == 200, switched.text
        assert switched.json()["credentialType"] == "secret_reference"
        assert switched.json()["hasPassword"] is False
        assert switched.json()["secretReference"] == "env:CORE_BANKING_DB_PASSWORD"
        row = fetch_profile_row(profile_id)
        assert row is not None
        assert row["password_ciphertext"] is None
        assert row["secret_reference"] == "env:CORE_BANKING_DB_PASSWORD"

        assert client.put(f"/api/databases/{profile_id}", json={}).status_code == 422
        assert (
            client.put(
                f"/api/databases/{profile_id}",
                json={"password": "x", "secretReference": "env:SOMETHING"},
            ).status_code
            == 422
        )
        assert client.put(f"/api/databases/{profile_id}", json={"name": None}).status_code == 422

        deleted = client.delete(f"/api/databases/{profile_id}")
        assert deleted.status_code == 204
        assert deleted.content == b""

        missing = client.get(f"/api/databases/{profile_id}")
        assert missing.status_code == 404
        assert missing.headers["content-type"].startswith("application/problem+json")
        assert missing.json()["code"] == "database_not_found"

        assert client.get("/api/databases").json()["total"] == 0
        row = fetch_profile_row(profile_id)
        assert row is not None
        assert row["archived_at"] is not None

        captured = capsys.readouterr()
        assert secret not in captured.out
        assert secret not in captured.err
        assert "N3w!Passw0rd-2" not in captured.out
        assert "N3w!Passw0rd-2" not in captured.err


@pytest.mark.parametrize(
    ("overrides", "field", "error_type"),
    [
        ({"host": "https://db.internal"}, "body.host", None),
        ({"host": "evil.example.com"}, "body.host", "policy_denied"),
        ({"host": "10.20.30.40"}, "body.host", "policy_denied"),
        ({"host": "db.internal"}, "body.host", "policy_denied"),
        ({"port": 6543}, "body.port", "policy_denied"),
        ({"port": 70000}, "body.port", None),
        ({"port": 0}, "body.port", None),
        ({"environment": "staging"}, "body.environment", None),
        ({"tlsMode": "bogus"}, "body.tlsMode", None),
        ({"secretReference": "vault:secret/db"}, "body.secretReference", None),
        ({"name": "   "}, "body.name", None),
        ({"databaseName": "bad db"}, "body.databaseName", None),
        ({"username": "bad user"}, "body.username", None),
        ({"port": 5432, "password": "S3cret", "secretReference": "env:OTHER"}, "body", None),
    ],
)
def test_create_validation_and_policy(
    client_factory: ClientFactory,
    overrides: dict[str, object],
    field: str,
    error_type: str | None,
) -> None:
    with client_factory(DEMO_MODE="false", CREDENTIAL_ENCRYPTION_KEY=new_key()) as client:
        response = client.post("/api/databases", json=live_payload(**overrides))

    assert response.status_code == 422, response.text
    assert response.headers["content-type"].startswith("application/problem+json")
    body = response.json()
    assert body["code"] == "validation_error"
    matches = [error for error in body["errors"] if error["field"] == field]
    assert matches, body["errors"]
    if error_type is not None:
        assert any(error["type"] == error_type for error in matches)


def test_create_requires_exactly_one_credential(client_factory: ClientFactory) -> None:
    with client_factory(DEMO_MODE="false", CREDENTIAL_ENCRYPTION_KEY=new_key()) as client:
        payload = live_payload()
        payload.pop("password")
        response = client.post("/api/databases", json=payload)
        assert response.status_code == 422
        assert "credential" in json.dumps(response.json()["errors"]).lower()


def test_conflicts_and_reuse_after_delete(client_factory: ClientFactory) -> None:
    with client_factory(DEMO_MODE="false", CREDENTIAL_ENCRYPTION_KEY=new_key()) as client:
        first = client.post(
            "/api/databases",
            json=live_payload(name="alpha-db", databaseName="alpha", host="127.0.0.1", port=5432, username="alpha_user"),
        )
        assert first.status_code == 201
        profile_id = first.json()["id"]

        duplicate_name = client.post(
            "/api/databases",
            json=live_payload(name="alpha-db", databaseName="other", host="127.0.0.1", port=5432, username="other_user"),
        )
        assert duplicate_name.status_code == 409
        assert duplicate_name.json()["code"] == "database_name_conflict"

        duplicate_target = client.post(
            "/api/databases",
            json=live_payload(name="alpha-db-copy", databaseName="alpha", host="127.0.0.1", port=5432, username="other_user"),
        )
        assert duplicate_target.status_code == 409
        assert duplicate_target.json()["code"] == "database_target_conflict"

        assert client.delete(f"/api/databases/{profile_id}").status_code == 204

        recreated = client.post(
            "/api/databases",
            json=live_payload(name="alpha-db", databaseName="alpha", host="127.0.0.1", port=5432, username="alpha_user"),
        )
        assert recreated.status_code == 201
        assert recreated.json()["name"] == "alpha-db"
        assert client.get("/api/databases").json()["total"] == 1


def test_validation_reports_normalized_host(client_factory: ClientFactory) -> None:
    with client_factory(
        DEMO_MODE="false",
        CREDENTIAL_ENCRYPTION_KEY=new_key(),
        ALLOWED_DATABASE_HOSTS="localhost",
        ALLOWED_DATABASE_PORTS="5432",
    ) as client:
        response = client.post(
            "/api/databases",
            json=live_payload(host="LOCALHOST.", port=5432, databaseName="norm_db", username="normalizer"),
        )
    assert response.status_code == 201, response.text
    assert response.json()["host"] == "localhost"


def test_list_filters(client_factory: ClientFactory) -> None:
    target = connection_target()
    env = {
        "DEMO_MODE": "false",
        "CREDENTIAL_ENCRYPTION_KEY": new_key(),
        **policy_env(),
    }
    with client_factory(**env) as client:
        alpha = client.post(
            "/api/databases",
            json=live_payload(
                name="alpha-core",
                environment="production",
                host=str(target["host"]),
                port=int(target["port"]),
                databaseName=str(target["database"]),
                username=str(target["username"]),
                password="trust-password",
            ),
        )
        assert alpha.status_code == 201, alpha.text
        alpha_id = alpha.json()["id"]
        alpha_test = client.post(f"/api/databases/{alpha_id}/test-connection")
        assert alpha_test.status_code == 200 and alpha_test.json()["success"] is True

        beta = client.post(
            "/api/databases",
            json=live_payload(
                name="beta-payments",
                environment="uat",
                host=str(target["host"]),
                port=int(target["port"]),
                databaseName="db_sentinel_missing_beta",
                username=str(target["username"]),
                password="trust-password",
            ),
        )
        assert beta.status_code == 201, beta.text
        beta_id = beta.json()["id"]
        beta_test = client.post(f"/api/databases/{beta_id}/test-connection")
        assert beta_test.status_code == 200 and beta_test.json()["success"] is False

        gamma = client.post(
            "/api/databases",
            json=live_payload(
                name="gamma-reports",
                environment="development",
                host="127.0.0.1",
                port=5432,
                databaseName="gamma_reports",
                username="gamma_user",
            ),
        )
        assert gamma.status_code == 201, gamma.text

        def names(**params: str) -> list[str]:
            response = client.get("/api/databases", params=params)
            assert response.status_code == 200, response.text
            return [item["name"] for item in response.json()["items"]]

        assert names() == ["alpha-core", "beta-payments", "gamma-reports"]
        assert names(environment="production") == ["alpha-core"]
        assert names(environment="uat") == ["beta-payments"]
        assert names(environment="development") == ["gamma-reports"]
        assert names(connectionStatus="CONNECTED") == ["alpha-core"]
        assert names(connectionStatus="FAILED") == ["beta-payments"]
        assert names(connectionStatus="UNKNOWN") == ["gamma-reports"]
        assert names(search="payments") == ["beta-payments"]
        assert names(search="GAMMA_REPORTS") == ["gamma-reports"]
        assert names(search="nonexistent") == []
        assert names(search="Core Banking") == ["alpha-core", "beta-payments", "gamma-reports"]
        assert names(environment="uat", search="alpha") == []
        assert names(search="%") == []
        assert names(search="_missing_") == ["beta-payments"]
        assert client.get("/api/databases", params={"environment": "staging"}).status_code == 422
        assert client.get("/api/databases", params={"connectionStatus": "BROKEN"}).status_code == 422


def test_live_connection_test_against_real_postgresql(
    client_factory: ClientFactory, capsys: pytest.CaptureFixture[str]
) -> None:
    target = connection_target()
    password = "Test-Trust-Password-987"
    env = {"DEMO_MODE": "false", "CREDENTIAL_ENCRYPTION_KEY": new_key(), **policy_env()}
    with client_factory(**env) as client:
        created = client.post(
            "/api/databases",
            json=live_payload(
                name="real-target",
                environment="uat",
                host=str(target["host"]),
                port=int(target["port"]),
                databaseName=str(target["database"]),
                username=str(target["username"]),
                password=password,
            ),
        )
        assert created.status_code == 201, created.text
        profile_id = created.json()["id"]

        response = client.post(f"/api/databases/{profile_id}/test-connection")
        assert response.status_code == 200, response.text
        result = response.json()
        assert result["profileId"] == profile_id
        assert result["success"] is True
        assert result["dataSource"] == "live"
        assert result["simulated"] is False
        assert result["latencyMs"] >= 1
        assert result["serverVersion"] and "PostgreSQL" in result["serverVersion"]
        assert result["errorCode"] is None
        assert result["errorMessage"] is None
        assert result["testedAt"]
        assert password not in response.text

        detail = client.get(f"/api/databases/{profile_id}").json()
        assert detail["connectionStatus"] == "CONNECTED"
        assert detail["lastConnectionCheckedAt"] is not None
        assert detail["lastConnectionLatencyMs"] == result["latencyMs"]
        assert detail["lastServerVersion"] == result["serverVersion"]
        assert detail["lastConnectionErrorCode"] is None
        assert detail["lastConnectionErrorMessage"] is None

        failing = client.post(
            "/api/databases",
            json=live_payload(
                name="missing-database-target",
                environment="development",
                host=str(target["host"]),
                port=int(target["port"]),
                databaseName="db_sentinel_missing_database",
                username=str(target["username"]),
                password=password,
            ),
        )
        assert failing.status_code == 201, failing.text
        failing_id = failing.json()["id"]
        failed_response = client.post(f"/api/databases/{failing_id}/test-connection")
        assert failed_response.status_code == 200, failed_response.text
        failed = failed_response.json()
        assert failed["success"] is False
        assert failed["dataSource"] == "live"
        assert failed["simulated"] is False
        assert failed["errorCode"] == "database_not_found"
        assert failed["errorMessage"]
        assert failed["serverVersion"] is None
        assert failed["latencyMs"] >= 1
        assert password not in failed_response.text

        failed_detail = client.get(f"/api/databases/{failing_id}").json()
        assert failed_detail["connectionStatus"] == "FAILED"
        assert failed_detail["lastConnectionErrorCode"] == "database_not_found"
        assert failed_detail["lastConnectionErrorMessage"] == failed["errorMessage"]
        assert failed_detail["lastConnectionCheckedAt"] is not None

        overview = client.get("/api/overview").json()
        assert overview["summary"]["totalDatabases"] == 2
        assert overview["mockMode"] is False
        assert overview["dataSource"] == "live"

        captured = capsys.readouterr()
        assert password not in captured.out
        assert password not in captured.err


def test_tls_verification_is_enforced(client_factory: ClientFactory) -> None:
    target = connection_target()
    env = {"DEMO_MODE": "false", "CREDENTIAL_ENCRYPTION_KEY": new_key(), **policy_env()}
    with client_factory(**env) as client:
        created = client.post(
            "/api/databases",
            json=live_payload(
                name="tls-verify-target",
                host=str(target["host"]),
                port=int(target["port"]),
                databaseName=str(target["database"]),
                username=str(target["username"]),
                password="trust-password",
                tlsMode="verify-full",
            ),
        )
        assert created.status_code == 201, created.text
        response = client.post(f"/api/databases/{created.json()['id']}/test-connection")
        assert response.status_code == 200, response.text
        result = response.json()
        # The test PostgreSQL server does not present a trusted certificate for the target host,
        # so verify-full must refuse the connection instead of silently falling back.
        assert result["success"] is False
        assert result["errorCode"] == "tls_error"
        assert result["errorMessage"]
        assert "tls" in result["errorMessage"].lower() or "ssl" in result["errorMessage"].lower() or "certificate" in result["errorMessage"].lower()
        detail = client.get(f"/api/databases/{created.json()['id']}").json()
        assert detail["connectionStatus"] == "FAILED"


def test_secret_reference_resolution(
    client_factory: ClientFactory, monkeypatch: pytest.MonkeyPatch
) -> None:
    target = connection_target()
    env = {"DEMO_MODE": "false", **policy_env()}
    reference_var = "SENTINEL_IT_DB_PASSWORD"
    secret_value = "env-secret-value-xyz-123"
    monkeypatch.delenv(reference_var, raising=False)
    with client_factory(**env) as client:
        created = client.post(
            "/api/databases",
            json=live_payload(
                name="secret-ref-target",
                host=str(target["host"]),
                port=int(target["port"]),
                databaseName=str(target["database"]),
                username=str(target["username"]),
                password=None,
                secretReference=f"env:{reference_var}",
            ),
        )
        assert created.status_code == 201, created.text
        body = created.json()
        profile_id = body["id"]
        assert body["hasPassword"] is False
        assert body["credentialType"] == "secret_reference"
        assert body["secretReference"] == f"env:{reference_var}"
        row = fetch_profile_row(profile_id)
        assert row is not None
        assert row["password_ciphertext"] is None
        assert row["secret_reference"] == f"env:{reference_var}"

        unresolved = client.post(f"/api/databases/{profile_id}/test-connection")
        assert unresolved.status_code == 200, unresolved.text
        unresolved_body = unresolved.json()
        assert unresolved_body["success"] is False
        assert unresolved_body["errorCode"] == "secret_unavailable"
        assert f"env:{reference_var}" in unresolved_body["errorMessage"]
        assert unresolved_body["dataSource"] == "live"
        assert unresolved_body["simulated"] is False

        monkeypatch.setenv(reference_var, secret_value)
        resolved = client.post(f"/api/databases/{profile_id}/test-connection")
        assert resolved.status_code == 200, resolved.text
        resolved_body = resolved.json()
        assert resolved_body["success"] is True, resolved_body
        assert resolved_body["dataSource"] == "live"
        assert resolved_body["simulated"] is False
        assert resolved_body["serverVersion"] and "PostgreSQL" in resolved_body["serverVersion"]
        assert secret_value not in resolved.text
        row = fetch_profile_row(profile_id)
        assert row is not None
        assert row["password_ciphertext"] is None
        assert secret_value not in json.dumps(row, default=str)


def test_policy_is_rechecked_when_testing_connection(client_factory: ClientFactory) -> None:
    target = connection_target()
    create_env = {"DEMO_MODE": "false", "CREDENTIAL_ENCRYPTION_KEY": new_key(), **policy_env()}
    with client_factory(**create_env) as client:
        created = client.post(
            "/api/databases",
            json=live_payload(
                name="policy-target",
                host="127.0.0.1",
                port=int(target["port"]),
                databaseName=str(target["database"]),
                username=str(target["username"]),
                password="trust-password",
            ),
        )
        assert created.status_code == 201, created.text
        profile_id = created.json()["id"]

    restricted_env = {
        "DEMO_MODE": "false",
        "CREDENTIAL_ENCRYPTION_KEY": new_key(),
        "ALLOWED_DATABASE_HOSTS": "localhost",
        "ALLOWED_DATABASE_PORTS": str(target["port"]),
    }
    with client_factory(**restricted_env) as client:
        denied = client.post(f"/api/databases/{profile_id}/test-connection")
        assert denied.status_code == 403, denied.text
        assert denied.headers["content-type"].startswith("application/problem+json")
        assert denied.json()["code"] == "destination_not_allowed"
        detail = client.get(f"/api/databases/{profile_id}").json()
        assert detail["connectionStatus"] == "UNKNOWN"
        assert detail["lastConnectionCheckedAt"] is None


def test_update_resets_connection_state_and_rotates_password(client_factory: ClientFactory) -> None:
    target = connection_target()
    key = new_key()
    env = {"DEMO_MODE": "false", "CREDENTIAL_ENCRYPTION_KEY": key, **policy_env()}
    with client_factory(**env) as client:
        created = client.post(
            "/api/databases",
            json=live_payload(
                name="state-target",
                host="127.0.0.1",
                port=int(target["port"]),
                databaseName=str(target["database"]),
                username=str(target["username"]),
                password="initial-password",
            ),
        )
        assert created.status_code == 201, created.text
        profile_id = created.json()["id"]
        tested = client.post(f"/api/databases/{profile_id}/test-connection")
        assert tested.json()["success"] is True, tested.text

        cosmetic = client.put(
            f"/api/databases/{profile_id}", json={"description": "Updated notes", "ownerTeam": "New Team"}
        )
        assert cosmetic.status_code == 200, cosmetic.text
        assert cosmetic.json()["connectionStatus"] == "CONNECTED"
        assert cosmetic.json()["lastConnectionCheckedAt"] is not None

        new_password = "rotated-password-42"
        rotated = client.put(f"/api/databases/{profile_id}", json={"password": new_password})
        assert rotated.status_code == 200, rotated.text
        rotated_body = rotated.json()
        assert rotated_body["connectionStatus"] == "UNKNOWN"
        assert rotated_body["lastConnectionCheckedAt"] is None
        assert rotated_body["lastConnectionLatencyMs"] is None
        assert rotated_body["lastServerVersion"] is None
        assert rotated_body["lastConnectionErrorCode"] is None
        assert rotated_body["hasPassword"] is True
        assert new_password not in rotated.text
        row = fetch_profile_row(profile_id)
        assert row is not None
        assert Fernet(key.encode()).decrypt(str(row["password_ciphertext"]).encode()).decode() == new_password

        retested = client.post(f"/api/databases/{profile_id}/test-connection")
        assert retested.json()["success"] is True, retested.text
        changed_host = client.put(f"/api/databases/{profile_id}", json={"host": "localhost"})
        assert changed_host.status_code == 200, changed_host.text
        assert changed_host.json()["host"] == "localhost"
        assert changed_host.json()["connectionStatus"] == "UNKNOWN"
        assert changed_host.json()["lastConnectionCheckedAt"] is None


def test_encryption_key_missing_rejects_password_creation(client_factory: ClientFactory) -> None:
    with client_factory(DEMO_MODE="false") as client:
        response = client.post("/api/databases", json=live_payload(name="no-key-target"))
        assert response.status_code == 503
        assert response.headers["content-type"].startswith("application/problem+json")
        assert response.json()["code"] == "credential_encryption_unavailable"
        assert client.get("/api/databases").json()["total"] == 0

        payload = live_payload(name="secret-ref-without-key")
        payload.pop("password")
        payload["secretReference"] = "env:SOME_DB_PASSWORD"
        created = client.post("/api/databases", json=payload)
        assert created.status_code == 201, created.text
        assert created.json()["credentialType"] == "secret_reference"


def test_demo_mode_seeds_read_only_profiles_and_is_hidden_when_disabled(
    client_factory: ClientFactory,
) -> None:
    with client_factory(DEMO_MODE="true") as client:
        health = client.get("/api/health").json()
        assert health["mockMode"] is True
        assert health["dataSource"] == "mock"

        listing = client.get("/api/databases")
        assert listing.status_code == 200
        body = listing.json()
        assert body["total"] == 6
        assert body["demoMode"] is True
        items = body["items"]
        assert {item["dataSource"] for item in items} == {"mock"}
        assert all(item["isDemo"] is True and item["isReadOnly"] is True for item in items)
        assert all(item["hasPassword"] is False and item["credentialType"] == "none" for item in items)
        assert all(item["secretReference"] is None for item in items)
        assert all(item["engine"] == "postgresql" for item in items)
        names = {item["name"] for item in items}
        assert {
            "core-banking-prod",
            "payments-uat",
            "reporting-dev",
            "cards-prod",
            "analytics-uat",
            "legacy-reports-dev",
        } <= names
        for item in items:
            row = fetch_profile_row(item["id"])
            assert row is not None
            assert row["data_source"] == "mock"
            assert row["password_ciphertext"] is None

        by_name = {item["name"]: item for item in items}
        core = by_name["core-banking-prod"]
        cards = by_name["cards-prod"]
        legacy = by_name["legacy-reports-dev"]
        assert core["connectionStatus"] == "CONNECTED"
        assert core["lastConnectionLatencyMs"] == 18
        assert "simulated" in core["lastServerVersion"]
        assert cards["connectionStatus"] == "FAILED"
        assert cards["lastConnectionErrorCode"] == "connection_timeout"
        assert legacy["isEnabled"] is False

        assert client.get("/api/databases", params={"search": "core"}).json()["total"] == 1
        assert client.get("/api/databases", params={"environment": "production"}).json()["total"] == 2
        assert client.get("/api/databases", params={"environment": "uat"}).json()["total"] == 2
        assert client.get("/api/databases", params={"environment": "development"}).json()["total"] == 2
        assert client.get("/api/databases", params={"connectionStatus": "FAILED"}).json()["total"] == 2
        assert client.get("/api/databases", params={"connectionStatus": "CONNECTED"}).json()["total"] == 4

        mock_tested = client.post(f"/api/databases/{cards['id']}/test-connection")
        assert mock_tested.status_code == 200, mock_tested.text
        result = mock_tested.json()
        assert result["success"] is False
        assert result["simulated"] is True
        assert result["dataSource"] == "mock"
        assert result["errorCode"] == "connection_timeout"
        assert result["latencyMs"] == 5001

        healthy_tested = client.post(f"/api/databases/{core['id']}/test-connection")
        assert healthy_tested.status_code == 200
        healthy_result = healthy_tested.json()
        assert healthy_result["success"] is True
        assert healthy_result["simulated"] is True
        assert healthy_result["dataSource"] == "mock"
        assert healthy_result["latencyMs"] == 18
        assert "simulated" in healthy_result["serverVersion"]

        refused_update = client.put(f"/api/databases/{core['id']}", json={"description": "changed"})
        assert refused_update.status_code == 403
        assert refused_update.json()["code"] == "demo_profile_read_only"
        refused_delete = client.delete(f"/api/databases/{core['id']}")
        assert refused_delete.status_code == 403
        assert refused_delete.json()["code"] == "demo_profile_read_only"

        overview = client.get("/api/overview").json()
        assert overview["mockMode"] is True
        assert overview["dataSource"] == "mock"
        assert overview["summary"]["totalDatabases"] == 6
        assert overview["summary"]["enabledDatabases"] == 5
        assert overview["summary"]["pausedDatabases"] == 1
        assert overview["summary"]["unknown"] == 6
        assert overview["attention"] == []

    # Reopening in demo mode is idempotent: no duplicate profiles are seeded.
    with client_factory(DEMO_MODE="true") as client:
        assert client.get("/api/databases").json()["total"] == 6

    # Turning DEMO_MODE off hides mock profiles from list, detail, test and overview.
    with client_factory(DEMO_MODE="false") as client:
        assert client.get("/api/databases").json()["total"] == 0
        assert client.get("/api/databases").json()["demoMode"] is False
        assert client.get(f"/api/databases/{core['id']}").status_code == 404
        assert client.post(f"/api/databases/{core['id']}/test-connection").status_code == 404
        assert client.get("/api/health").json()["mockMode"] is False
        overview = client.get("/api/overview").json()
        assert overview["mockMode"] is False
        assert overview["dataSource"] == "live"
        assert overview["summary"]["totalDatabases"] == 0


def test_demo_and_live_profiles_never_mix_results(client_factory: ClientFactory) -> None:
    target = connection_target()
    password = "demo-mix-live-password"
    env = {"DEMO_MODE": "true", "CREDENTIAL_ENCRYPTION_KEY": new_key(), **policy_env()}
    with client_factory(**env) as client:
        initial = client.get("/api/databases").json()
        assert initial["total"] == 6
        mock_id = next(item["id"] for item in initial["items"] if item["name"] == "core-banking-prod")

        created = client.post(
            "/api/databases",
            json=live_payload(
                name="live-core-banking",
                environment="uat",
                host=str(target["host"]),
                port=int(target["port"]),
                databaseName=str(target["database"]),
                username=str(target["username"]),
                password=password,
            ),
        )
        assert created.status_code == 201, created.text
        live_id = created.json()["id"]
        assert created.json()["dataSource"] == "live"
        assert created.json()["isDemo"] is False
        assert created.json()["isReadOnly"] is False

        listing = client.get("/api/databases").json()
        assert listing["total"] == 7
        live_item = next(item for item in listing["items"] if item["id"] == live_id)
        mock_item = next(item for item in listing["items"] if item["id"] == mock_id)
        assert live_item["dataSource"] == "live"
        assert mock_item["dataSource"] == "mock"

        live_result = client.post(f"/api/databases/{live_id}/test-connection")
        assert live_result.status_code == 200, live_result.text
        live_body = live_result.json()
        assert live_body["success"] is True
        assert live_body["simulated"] is False
        assert live_body["dataSource"] == "live"
        assert "PostgreSQL" in live_body["serverVersion"]
        assert "simulated" not in live_body["serverVersion"].lower()

        mock_result = client.post(f"/api/databases/{mock_id}/test-connection")
        assert mock_result.status_code == 200
        mock_body = mock_result.json()
        assert mock_body["simulated"] is True
        assert mock_body["dataSource"] == "mock"
        assert "simulated" in mock_body["serverVersion"]

        # Demo mode never bypasses the outbound connection policy for live profiles.
        disallowed = client.post(
            "/api/databases",
            json=live_payload(name="not-allowed", host="198.51.100.10", databaseName="blocked"),
        )
        assert disallowed.status_code == 422
        assert any(error["type"] == "policy_denied" for error in disallowed.json()["errors"])

        # Live profiles remain editable while demo mode is on.
        edited = client.put(f"/api/databases/{live_id}", json={"description": "Edited live profile"})
        assert edited.status_code == 200
        assert edited.json()["description"] == "Edited live profile"
        deleted = client.delete(f"/api/databases/{live_id}")
        assert deleted.status_code == 204
        assert client.get("/api/databases").json()["total"] == 6

        overview = client.get("/api/overview").json()
        assert overview["mockMode"] is True
        assert overview["dataSource"] == "mock"
        assert overview["summary"]["totalDatabases"] == 6
