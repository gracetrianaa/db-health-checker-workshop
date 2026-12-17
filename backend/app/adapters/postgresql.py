from __future__ import annotations

import asyncio
import logging
import math
import re
from typing import Any, Sequence

from psycopg import AsyncConnection
from psycopg.conninfo import make_conninfo

from app.adapters.postgres import classify_connection_error
from app.db.models import DatabaseProfile
from app.health.errors import ReadOnlySqlViolation
from app.health.protocols import MonitoringPrivileges

logger = logging.getLogger("app.adapters.postgresql")

_APPLICATION_NAME = "db-sentinel-health-check"

# Only single-statement read-only queries are permitted. The session itself is
# also switched to default_transaction_read_only = on as a database-enforced
# second line of defence.
_ALLOWED_PREFIXES = ("select", "with", "show")
_FORBIDDEN_KEYWORDS = re.compile(
    r"\b(insert|update|delete|drop|alter|create|truncate|grant|revoke|copy|vacuum|reindex|cluster|"
    r"merge|call|do|analyze|refresh|discard|prepare|execute|deallocate|comment)\b",
    re.IGNORECASE,
)
_FORBIDDEN_FUNCTIONS = re.compile(
    r"\b(pg_terminate_backend|pg_cancel_backend|pg_reload_conf|pg_rotate_logfile|pg_switch_wal|"
    r"pg_create_restore_point|pg_promote|pg_backup_start|pg_backup_stop|pg_start_backup|pg_stop_backup|"
    r"set_config|lo_import|lo_export|lo_create|lo_unlink|lo_from_bytea|dblink|dblink_exec|"
    r"pg_file_write|pg_file_rename|pg_file_unlink|pg_ls_dir|pg_read_file|pg_read_binary_file|"
    r"pg_stat_file|pg_advisory_lock|pg_advisory_xact_lock|pg_try_advisory_lock)\b",
    re.IGNORECASE,
)

_PRIVILEGES_SQL = """
SELECT COALESCE((SELECT rolsuper FROM pg_roles WHERE rolname = current_user), false) AS is_superuser,
       pg_has_role(current_user, 'pg_monitor', 'MEMBER') AS is_pg_monitor,
       pg_has_role(current_user, 'pg_read_all_stats', 'MEMBER') AS is_pg_read_all_stats
"""

_SESSION_SETUP_SQL = (
    "SELECT set_config('statement_timeout', %s, false), "
    "set_config('lock_timeout', %s, false), "
    "set_config('default_transaction_read_only', 'on', false)"
)


def assert_read_only_sql(sql: str) -> None:
    """Reject anything that is not a single read-only SELECT/WITH/SHOW statement."""

    stripped = sql.strip()
    if not stripped:
        raise ReadOnlySqlViolation("Empty SQL statement is not allowed.")
    if ";" in stripped:
        raise ReadOnlySqlViolation("Multiple SQL statements are not allowed.")
    lowered = stripped.lower()
    if not lowered.startswith(_ALLOWED_PREFIXES):
        raise ReadOnlySqlViolation("Only read-only SELECT, WITH, or SHOW statements are allowed.")
    match = _FORBIDDEN_KEYWORDS.search(stripped)
    if match is not None:
        raise ReadOnlySqlViolation(
            f"Statement contains a non-read-only keyword: {match.group(1).upper()}."
        )
    match = _FORBIDDEN_FUNCTIONS.search(stripped)
    if match is not None:
        raise ReadOnlySqlViolation(
            f"Statement calls a function that is not permitted for monitoring checks: {match.group(1)}."
        )


class PostgresQuerySession:
    """Read-only query wrapper over a live psycopg connection."""

    def __init__(self, connection: AsyncConnection, *, statement_timeout_ms: int) -> None:
        self._connection = connection
        self._statement_timeout_ms = statement_timeout_ms
        self._privileges: MonitoringPrivileges | None = None

    async def _fetch(self, sql: str, params: Sequence[Any] | None = None) -> list[dict[str, Any]]:
        assert_read_only_sql(sql)
        cursor = await self._connection.execute(sql, params)
        description = getattr(cursor, "description", None)
        if not description:
            return []
        columns = [column.name for column in description]
        rows = await cursor.fetchall()
        return [dict(zip(columns, row, strict=True)) for row in rows]

    async def fetch_all(
        self, sql: str, params: Sequence[Any] | None = None
    ) -> list[dict[str, Any]]:
        return await self._fetch(sql, params)

    async def fetch_one(
        self, sql: str, params: Sequence[Any] | None = None
    ) -> dict[str, Any] | None:
        rows = await self._fetch(sql, params)
        return rows[0] if rows else None

    async def privileges(self) -> MonitoringPrivileges:
        if self._privileges is None:
            row = await self.fetch_one(_PRIVILEGES_SQL)
            if row is None:
                self._privileges = MonitoringPrivileges()
            else:
                self._privileges = MonitoringPrivileges(
                    is_superuser=bool(row.get("is_superuser")),
                    is_pg_monitor=bool(row.get("is_pg_monitor")),
                    is_pg_read_all_stats=bool(row.get("is_pg_read_all_stats")),
                )
        return self._privileges

    async def close(self) -> None:
        await self._connection.close()


class PostgresHealthAdapter:
    """Connects to a registered PostgreSQL instance with a read-only, time-bounded session."""

    simulated = False

    def __init__(
        self,
        profile: DatabaseProfile,
        *,
        password: str | None,
        connect_timeout_seconds: float,
        statement_timeout_ms: int,
    ) -> None:
        self._profile = profile
        self._password = password
        self._connect_timeout_seconds = connect_timeout_seconds
        self._statement_timeout_ms = statement_timeout_ms

    def classify_connect_error(self, exc: Exception) -> tuple[str, str]:
        return classify_connection_error(exc, timeout_seconds=self._connect_timeout_seconds)

    async def connect(self) -> PostgresQuerySession:
        connect_timeout = max(1, math.ceil(self._connect_timeout_seconds))
        conninfo_kwargs: dict[str, object] = {
            "host": self._profile.host,
            "port": self._profile.port,
            "dbname": self._profile.database_name,
            "user": self._profile.username,
            "connect_timeout": connect_timeout,
            "sslmode": self._profile.tls_mode,
            "application_name": _APPLICATION_NAME,
        }
        if self._password is not None:
            conninfo_kwargs["password"] = self._password
        conninfo = make_conninfo(**conninfo_kwargs)

        connection = await asyncio.wait_for(
            AsyncConnection.connect(conninfo, autocommit=True),
            timeout=self._connect_timeout_seconds + 2.0,
        )
        try:
            lock_timeout_ms = min(self._statement_timeout_ms, 2000)
            cursor = await connection.execute(
                _SESSION_SETUP_SQL,
                (f"{self._statement_timeout_ms}ms", f"{lock_timeout_ms}ms"),
            )
            await cursor.fetchall()
        except Exception:
            try:
                await connection.close()
            except Exception:  # noqa: BLE001 - best-effort cleanup of a failed connection
                logger.debug("health_check.session_cleanup_failed", extra={"event": "health_check.session_cleanup_failed"})
            raise
        return PostgresQuerySession(connection, statement_timeout_ms=self._statement_timeout_ms)
