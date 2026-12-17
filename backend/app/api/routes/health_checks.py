from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.db.session import get_session
from app.schemas.health_check import HealthCheckRunListResponse, HealthCheckRunResponse
from app.services import health_checks as service

router = APIRouter()


@router.post(
    "/{database_id}/health-checks",
    response_model=HealthCheckRunResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Run a manual health check against a database profile",
)
async def run_health_check(
    database_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> HealthCheckRunResponse:
    return await service.run_manual_health_check(session, settings, database_id)


@router.get(
    "/{database_id}/health-checks",
    response_model=HealthCheckRunListResponse,
    summary="List health check runs for a database profile",
)
async def list_health_checks(
    database_id: uuid.UUID,
    limit: int = Query(default=20, ge=1, le=50),
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> HealthCheckRunListResponse:
    return await service.list_health_checks(session, settings, database_id, limit=limit)


@router.get(
    "/{database_id}/health-checks/{run_id}",
    response_model=HealthCheckRunResponse,
    summary="Get one health check run with its per-check results",
)
async def get_health_check(
    database_id: uuid.UUID,
    run_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> HealthCheckRunResponse:
    return await service.get_health_check(session, settings, database_id, run_id)
