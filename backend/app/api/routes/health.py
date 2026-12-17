from __future__ import annotations

import logging
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Response, status
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.db.session import get_session
from app.schemas.system import DatabaseHealth, HealthResponse

logger = logging.getLogger("app.health")

router = APIRouter()


@router.get(
    "/health",
    response_model=HealthResponse,
    summary="API and application database health",
    responses={503: {"model": HealthResponse, "description": "Application database unavailable"}},
)
async def health(
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> Response:
    database_status = "connected"
    try:
        await session.execute(text("SELECT 1"))
    except SQLAlchemyError:
        database_status = "disconnected"
        logger.exception("health.database_check_failed", extra={"event": "health.database_check_failed"})

    healthy = database_status == "connected"
    payload = HealthResponse(
        status="ok" if healthy else "degraded",
        service=settings.app_name,
        version=settings.app_version,
        environment=settings.app_env,
        mock_mode=settings.demo_mode,
        data_source="mock" if settings.demo_mode else "live",
        database=DatabaseHealth(status=database_status),
        timestamp=datetime.now(timezone.utc),
    )

    if healthy:
        return payload

    return JSONResponse(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        content=payload.model_dump(mode="json", by_alias=True),
    )
