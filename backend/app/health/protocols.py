from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol, Sequence

from app.health.models import CheckResultData


@dataclass(frozen=True)
class MonitoringPrivileges:
    """Effective visibility of the connected monitoring role."""

    is_superuser: bool = False
    is_pg_monitor: bool = False
    is_pg_read_all_stats: bool = False

    @property
    def can_view_all_sessions(self) -> bool:
        return self.is_superuser or self.is_pg_monitor or self.is_pg_read_all_stats


class QuerySession(Protocol):
    """Read-only query surface used by every health check (live or simulated)."""

    async def fetch_all(
        self, sql: str, params: Sequence[Any] | None = None
    ) -> list[dict[str, Any]]: ...

    async def fetch_one(
        self, sql: str, params: Sequence[Any] | None = None
    ) -> dict[str, Any] | None: ...

    async def privileges(self) -> MonitoringPrivileges: ...

    async def close(self) -> None: ...


class HealthDataAdapter(Protocol):
    """Connection provider for one database profile."""

    simulated: bool

    def classify_connect_error(self, exc: Exception) -> tuple[str, str]: ...

    async def connect(self) -> QuerySession: ...


CheckList = Sequence[CheckResultData]
