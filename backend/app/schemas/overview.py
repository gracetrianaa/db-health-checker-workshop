from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from app.schemas.common import APIModel


class OverviewSummary(APIModel):
    total_databases: int
    enabled_databases: int
    paused_databases: int
    healthy: int
    warning: int
    critical: int
    unknown: int
    not_applicable: int


class AttentionItem(APIModel):
    id: uuid.UUID
    name: str
    environment: str
    scenario_key: str | None
    last_status: str
    last_checked_at: datetime | None


class RecentCheckItem(APIModel):
    id: uuid.UUID
    database_id: uuid.UUID
    database_name: str
    trigger_type: str
    execution_status: str
    overall_status: str | None
    started_at: datetime | None
    finished_at: datetime | None
    duration_ms: int | None
    scenario_key: str | None


class OverviewResponse(APIModel):
    mock_mode: bool
    data_source: Literal["mock", "live"]
    generated_at: datetime
    summary: OverviewSummary
    attention: list[AttentionItem]
    recent_checks: list[RecentCheckItem]
