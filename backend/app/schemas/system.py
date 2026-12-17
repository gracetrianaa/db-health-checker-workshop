from __future__ import annotations

from datetime import datetime
from typing import Literal

from app.schemas.common import APIModel


class DatabaseHealth(APIModel):
    status: Literal["connected", "disconnected"]


class HealthResponse(APIModel):
    status: Literal["ok", "degraded"]
    service: str
    version: str
    environment: str
    mock_mode: bool
    data_source: Literal["mock", "live"]
    database: DatabaseHealth
    timestamp: datetime
