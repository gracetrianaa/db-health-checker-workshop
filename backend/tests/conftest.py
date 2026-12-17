from __future__ import annotations

import os
from collections.abc import Callable, Iterator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from app.core.config import Settings, get_settings
from app.main import create_app

TEST_ENV_KEYS = (
    "DEMO_MODE",
    "CREDENTIAL_ENCRYPTION_KEY",
    "ALLOWED_DATABASE_HOSTS",
    "ALLOWED_DATABASE_PORTS",
    "CONNECTION_TIMEOUT_SECONDS",
)


@pytest.fixture(autouse=True)
def _clean_database_tables() -> Iterator[None]:
    """Keep the shared test application database empty before every test."""

    if os.environ.get("SKIP_DB_CLEANUP") == "1":
        yield
        return
    url = Settings().sqlalchemy_url
    sync_engine = create_engine(url.set(drivername="postgresql+psycopg"))
    try:
        with sync_engine.begin() as connection:
            connection.execute(
                text("TRUNCATE TABLE health_check_results, health_check_runs, database_profiles CASCADE")
            )
    finally:
        sync_engine.dispose()
    yield


@pytest.fixture(autouse=True)
def _reset_settings_cache() -> Iterator[None]:
    yield
    get_settings.cache_clear()


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    for key in TEST_ENV_KEYS:
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("DEMO_MODE", "false")
    get_settings.cache_clear()
    with TestClient(create_app()) as test_client:
        yield test_client


@pytest.fixture
def client_factory(monkeypatch: pytest.MonkeyPatch) -> Iterator[Callable[..., TestClient]]:
    """Build TestClient instances with explicit overrides for DEMO_MODE and policy settings."""

    def _make(**env: str) -> TestClient:
        for key in TEST_ENV_KEYS:
            monkeypatch.delenv(key, raising=False)
        for key, value in env.items():
            monkeypatch.setenv(key, value)
        get_settings.cache_clear()
        return TestClient(create_app())

    yield _make
    get_settings.cache_clear()
