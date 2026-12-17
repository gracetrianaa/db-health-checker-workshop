from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.db.session import get_session
from app.schemas.database import (
    ConnectionStatus,
    ConnectionTestResponse,
    DatabaseEnvironment,
    DatabaseListResponse,
    DatabaseProfileCreate,
    DatabaseProfileResponse,
    DatabaseProfileUpdate,
)
from app.services import database_profiles as service

router = APIRouter()


@router.get(
    "",
    response_model=DatabaseListResponse,
    summary="List PostgreSQL database profiles",
)
async def list_databases(
    search: str | None = Query(default=None, max_length=120),
    environment: DatabaseEnvironment | None = Query(default=None),
    connection_status: ConnectionStatus | None = Query(default=None, alias="connectionStatus"),
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> DatabaseListResponse:
    return await service.list_profiles(
        session,
        settings,
        search=search,
        environment=environment,
        connection_status=connection_status,
    )


@router.post(
    "",
    response_model=DatabaseProfileResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Register a PostgreSQL database profile",
)
async def create_database(
    payload: DatabaseProfileCreate,
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> DatabaseProfileResponse:
    return await service.create_profile(session, settings, payload)


@router.get(
    "/{database_id}",
    response_model=DatabaseProfileResponse,
    summary="Get a PostgreSQL database profile",
)
async def get_database(
    database_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> DatabaseProfileResponse:
    return await service.get_profile(session, settings, database_id)


@router.put(
    "/{database_id}",
    response_model=DatabaseProfileResponse,
    summary="Update a PostgreSQL database profile",
)
async def update_database(
    database_id: uuid.UUID,
    payload: DatabaseProfileUpdate,
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> DatabaseProfileResponse:
    return await service.update_profile(session, settings, database_id, payload)


@router.delete(
    "/{database_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a PostgreSQL database profile",
)
async def delete_database(
    database_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> Response:
    await service.delete_profile(session, settings, database_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/{database_id}/test-connection",
    response_model=ConnectionTestResponse,
    summary="Test connectivity for a database profile",
)
async def test_database_connection(
    database_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> ConnectionTestResponse:
    return await service.test_profile_connection(session, settings, database_id)
