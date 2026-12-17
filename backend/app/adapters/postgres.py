from __future__ import annotations

import asyncio
import logging
import math
import time

import psycopg
from psycopg import AsyncConnection
from psycopg.conninfo import make_conninfo

from app.adapters.base import ConnectionTestOutcome
from app.db.models import DatabaseProfile

logger = logging.getLogger("app.adapters.postgres")

_AUTH_SQLSTATES = {"28P01", "28000"}
_DNS_MARKERS = (
    "could not translate host name",
    "name or service not known",
    "nodename nor servname",
    "temporary failure in name resolution",
    "no address associated with hostname",
)
_TLS_MARKERS = ("ssl", "tls", "certificate verify failed", "self-signed certificate")


def _shorten(message: str, limit: int = 320) -> str:
    collapsed = " ".join(message.split())
    if len(collapsed) <= limit:
        return collapsed
    return collapsed[: limit - 1] + "\u2026"


def classify_connection_error(exc: Exception, *, timeout_seconds: float) -> tuple[str, str]:
    """Map a driver/network error to a stable code and a user-safe explanation."""

    diag = getattr(exc, "diag", None)
    sqlstate = getattr(exc, "sqlstate", None) or getattr(diag, "sqlstate", None)
    raw = str(exc) or exc.__class__.__name__
    lowered = raw.lower()

    if isinstance(exc, (TimeoutError, asyncio.TimeoutError)) or "timeout expired" in lowered or "timed out" in lowered:
        return (
            "connection_timeout",
            f"The connection attempt timed out after {timeout_seconds:g} s. Check network reachability and firewall rules.",
        )
    if sqlstate in _AUTH_SQLSTATES or "password authentication failed" in lowered or "authentication failed" in lowered:
        return (
            "authentication_failed",
            "PostgreSQL rejected the credentials. Check the username and the configured password or secret reference.",
        )
    if sqlstate == "3D000" or ('database "' in lowered and "does not exist" in lowered):
        return ("database_not_found", "The target database does not exist on the server.")
    if sqlstate == "42501" or "permission denied for database" in lowered:
        return ("insufficient_privileges", "The role does not have permission to connect or read server metadata.")
    if sqlstate == "57P03" or "starting up" in lowered or "not accepting connections" in lowered:
        return ("server_unavailable", "The PostgreSQL server is starting up or not accepting connections right now.")
    if sqlstate == "53300" or "too many clients" in lowered or "remaining connection slots" in lowered:
        return ("too_many_connections", "The server refused the connection because it has reached its client limit.")
    if any(marker in lowered for marker in _DNS_MARKERS):
        return ("dns_failure", "The hostname could not be resolved by the backend's DNS resolver.")
    if any(marker in lowered for marker in _TLS_MARKERS):
        return (
            "tls_error",
            f"TLS negotiation or certificate verification failed: {_shorten(raw)}",
        )
    if "connection refused" in lowered:
        return ("connection_refused", "The target host refused the connection on the configured port.")
    if "no route to host" in lowered or "network is unreachable" in lowered:
        return ("network_unreachable", "The target host is not reachable from the backend network.")
    if isinstance(exc, psycopg.Error):
        return ("connection_failed", f"PostgreSQL could not complete the connection: {_shorten(raw)}")
    return ("connection_failed", f"The connection test failed: {_shorten(raw)}")


class PostgresConnectionTester:
    """Real PostgreSQL connectivity test used only for profiles with data_source = 'live'."""

    def __init__(self, *, timeout_seconds: float) -> None:
        self._timeout_seconds = timeout_seconds

    async def test(self, profile: DatabaseProfile, *, password: str | None) -> ConnectionTestOutcome:
        connect_timeout = max(1, math.ceil(self._timeout_seconds))
        conninfo_kwargs: dict[str, object] = {
            "host": profile.host,
            "port": profile.port,
            "dbname": profile.database_name,
            "user": profile.username,
            "connect_timeout": connect_timeout,
            "sslmode": profile.tls_mode,
            "application_name": "db-sentinel-connection-test",
        }
        if password is not None:
            conninfo_kwargs["password"] = password
        conninfo = make_conninfo(**conninfo_kwargs)

        started = time.perf_counter()
        try:
            async with await asyncio.wait_for(
                AsyncConnection.connect(conninfo, autocommit=True),
                timeout=self._timeout_seconds + 2.0,
            ) as connection:
                cursor = await connection.execute("SELECT version()")
                row = await cursor.fetchone()
                server_version = str(row[0]) if row and row[0] else None
            latency_ms = max(1, round((time.perf_counter() - started) * 1000))
            return ConnectionTestOutcome(
                success=True,
                latency_ms=latency_ms,
                server_version=_shorten(server_version, 255) if server_version else None,
            )
        except Exception as exc:  # noqa: BLE001 - every failure becomes a sanitized outcome
            latency_ms = max(1, round((time.perf_counter() - started) * 1000))
            error_code, error_message = classify_connection_error(exc, timeout_seconds=self._timeout_seconds)
            if password and password in error_message:
                error_message = error_message.replace(password, "***")
            if not isinstance(exc, (psycopg.Error, OSError, TimeoutError, asyncio.TimeoutError)):
                logger.warning(
                    "connection_test.unexpected_error",
                    extra={"event": "connection_test.unexpected_error", "errorType": type(exc).__name__},
                )
            return ConnectionTestOutcome(
                success=False,
                latency_ms=latency_ms,
                error_code=error_code,
                error_message=error_message,
            )
