from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.db.session import get_session
from app.schemas.overview import OverviewResponse
from app.services.overview import build_overview

router = APIRouter()


@router.get("/overview", response_model=OverviewResponse, summary="Estate overview summary")
async def overview(
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> OverviewResponse:
    return await build_overview(session, settings)
