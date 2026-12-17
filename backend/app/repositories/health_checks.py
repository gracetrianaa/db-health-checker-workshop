from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.db.models import HealthCheckRun


class HealthCheckRepository:
    """Persistence access for health-check runs and their per-check results."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def add_run(self, run: HealthCheckRun) -> HealthCheckRun:
        self._session.add(run)
        await self._session.flush()
        return run

    async def get_run(self, run_id: uuid.UUID, *, database_id: uuid.UUID) -> HealthCheckRun | None:
        result = await self._session.execute(
            select(HealthCheckRun)
            .options(selectinload(HealthCheckRun.results))
            .where(HealthCheckRun.id == run_id, HealthCheckRun.database_id == database_id)
        )
        return result.scalar_one_or_none()

    async def list_runs(self, *, database_id: uuid.UUID, limit: int) -> list[HealthCheckRun]:
        result = await self._session.execute(
            select(HealthCheckRun)
            .options(selectinload(HealthCheckRun.results))
            .where(HealthCheckRun.database_id == database_id)
            .order_by(HealthCheckRun.created_at.desc(), HealthCheckRun.id.desc())
            .limit(limit)
        )
        return list(result.scalars().all())
