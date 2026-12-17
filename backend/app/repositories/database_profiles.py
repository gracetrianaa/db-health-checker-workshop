from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import DatabaseProfile

_ESCAPE_CHAR = "\\"


def _escape_like(term: str) -> str:
    return term.replace(_ESCAPE_CHAR, _ESCAPE_CHAR * 2).replace("%", "\\%").replace("_", "\\_")


class DatabaseProfileRepository:
    """Persistence access for the database profile inventory."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def list_active(
        self,
        *,
        include_mock: bool,
        search: str | None = None,
        environment: str | None = None,
        connection_status: str | None = None,
    ) -> list[DatabaseProfile]:
        statement = select(DatabaseProfile).where(DatabaseProfile.archived_at.is_(None))
        if include_mock:
            statement = statement.where(DatabaseProfile.data_source.in_(("mock", "live")))
        else:
            statement = statement.where(DatabaseProfile.data_source == "live")
        if environment:
            statement = statement.where(DatabaseProfile.environment == environment)
        if connection_status:
            statement = statement.where(DatabaseProfile.connection_status == connection_status)
        if search and search.strip():
            pattern = f"%{_escape_like(search.strip())}%"
            statement = statement.where(
                or_(
                    DatabaseProfile.name.ilike(pattern, escape=_ESCAPE_CHAR),
                    DatabaseProfile.host.ilike(pattern, escape=_ESCAPE_CHAR),
                    DatabaseProfile.database_name.ilike(pattern, escape=_ESCAPE_CHAR),
                    DatabaseProfile.owner_team.ilike(pattern, escape=_ESCAPE_CHAR),
                )
            )
        statement = statement.order_by(DatabaseProfile.name.asc())
        result = await self._session.execute(statement)
        return list(result.scalars().all())

    async def get_active(self, profile_id: uuid.UUID) -> DatabaseProfile | None:
        result = await self._session.execute(
            select(DatabaseProfile).where(
                DatabaseProfile.id == profile_id,
                DatabaseProfile.archived_at.is_(None),
            )
        )
        return result.scalar_one_or_none()

    async def find_active_by_name(self, name: str, *, exclude_id: uuid.UUID | None = None) -> DatabaseProfile | None:
        statement = select(DatabaseProfile).where(
            DatabaseProfile.name == name,
            DatabaseProfile.archived_at.is_(None),
        )
        if exclude_id is not None:
            statement = statement.where(DatabaseProfile.id != exclude_id)
        result = await self._session.execute(statement)
        return result.scalar_one_or_none()

    async def find_active_by_target(
        self,
        *,
        host: str,
        port: int,
        database_name: str,
        exclude_id: uuid.UUID | None = None,
    ) -> DatabaseProfile | None:
        statement = select(DatabaseProfile).where(
            DatabaseProfile.host == host,
            DatabaseProfile.port == port,
            DatabaseProfile.database_name == database_name,
            DatabaseProfile.archived_at.is_(None),
        )
        if exclude_id is not None:
            statement = statement.where(DatabaseProfile.id != exclude_id)
        result = await self._session.execute(statement)
        return result.scalar_one_or_none()

    async def find_active_mock_by_name(self, name: str) -> DatabaseProfile | None:
        result = await self._session.execute(
            select(DatabaseProfile).where(
                DatabaseProfile.name == name,
                DatabaseProfile.data_source == "mock",
                DatabaseProfile.archived_at.is_(None),
            )
        )
        return result.scalar_one_or_none()

    async def add(self, profile: DatabaseProfile) -> DatabaseProfile:
        self._session.add(profile)
        await self._session.flush()
        return profile

    async def archive(self, profile: DatabaseProfile) -> None:
        profile.archived_at = datetime.now(timezone.utc)
        profile.is_enabled = False
        await self._session.flush()
