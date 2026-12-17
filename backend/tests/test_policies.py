from __future__ import annotations

import pytest

from app.core.config import Settings
from app.core.policies import ConnectionPolicy, DestinationNotAllowedError, normalize_host


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("DB.Internal.", "db.internal"),
        ("  localhost  ", "localhost"),
        ("127.0.0.1", "127.0.0.1"),
        ("[::1]", "::1"),
        ("0:0:0:0:0:0:0:1", "::1"),
    ],
)
def test_normalize_host_accepts_valid_values(raw: str, expected: str) -> None:
    assert normalize_host(raw) == expected


@pytest.mark.parametrize(
    "raw",
    [
        "",
        "   ",
        "https://db.internal",
        "db.internal/path",
        "host name",
        "user@host",
        "host:5432",
        "-leading.example",
        "a" * 254,
    ],
)
def test_normalize_host_rejects_invalid_values(raw: str) -> None:
    with pytest.raises(ValueError):
        normalize_host(raw)


def _policy(hosts: str, ports: str) -> ConnectionPolicy:
    return ConnectionPolicy.from_settings(
        Settings(
            postgres_host="localhost",
            postgres_user="u",
            postgres_password="p",
            postgres_db="d",
            allowed_database_hosts=hosts,
            allowed_database_ports=ports,
        )
    )


def test_policy_allows_exact_wildcard_cidr_and_port_ranges() -> None:
    policy = _policy("localhost,*.svc.internal,10.0.0.0/24,::1", "5432,6000-6002,7000")

    for host, port in [
        ("localhost", 5432),
        ("api.svc.internal", 6000),
        ("a.b.svc.internal", 6002),
        ("10.0.0.5", 7000),
        ("::1", 5432),
    ]:
        policy.validate_destination(host, port)

    for host, port in [
        ("other.internal", 5432),
        ("svc.internal", 5432),
        ("api.svc.internal", 5431),
        ("api.svc.internal", 6003),
        ("10.0.1.5", 5432),
        ("notlocalhost", 5432),
    ]:
        with pytest.raises(DestinationNotAllowedError) as excinfo:
            policy.validate_destination(host, port)
        assert excinfo.value.field in {"host", "port"}


def test_policy_error_identifies_field_and_setting() -> None:
    policy = _policy("localhost", "5432")

    with pytest.raises(DestinationNotAllowedError) as host_error:
        policy.validate_destination("example.com", 5432)
    assert host_error.value.field == "host"
    assert "ALLOWED_DATABASE_HOSTS" in host_error.value.message

    with pytest.raises(DestinationNotAllowedError) as port_error:
        policy.validate_destination("localhost", 5433)
    assert port_error.value.field == "port"
    assert "ALLOWED_DATABASE_PORTS" in port_error.value.message
