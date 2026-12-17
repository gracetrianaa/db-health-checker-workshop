from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import Field

from app.db.models import HealthCheckResult, HealthCheckRun
from app.schemas.common import APIModel

HealthCheckStatus = Literal["HEALTHY", "WARNING", "CRITICAL", "UNKNOWN", "NOT_APPLICABLE"]
TriggerType = Literal["scheduled", "manual"]
ExecutionStatus = Literal["QUEUED", "RUNNING", "SUCCEEDED", "FAILED", "CANCELLED"]
DataSource = Literal["mock", "live"]


class HealthCheckResultResponse(APIModel):
    id: uuid.UUID
    key: str
    name: str
    category: str
    status: HealthCheckStatus
    actual_value: str | None
    value_numeric: float | None
    unit: str | None
    expected_threshold: str | None
    threshold_warning: float | None
    threshold_critical: float | None
    description: str | None
    recommendation: str | None
    error_code: str | None
    error_details: str | None
    executed_at: datetime | None
    duration_ms: int | None
    details: dict[str, Any] = Field(default_factory=dict)
    display_order: int

    @classmethod
    def from_result(cls, result: HealthCheckResult) -> "HealthCheckResultResponse":
        return cls(
            id=result.id,
            key=result.metric_key,
            name=result.label,
            category=result.category,
            status=result.status,  # type: ignore[arg-type]
            actual_value=result.value_text,
            value_numeric=result.value_numeric,
            unit=result.unit,
            expected_threshold=result.expected_threshold,
            threshold_warning=result.threshold_warning,
            threshold_critical=result.threshold_critical,
            description=result.description,
            recommendation=result.recommendation,
            error_code=result.reason_code,
            error_details=result.reason_message,
            executed_at=result.executed_at,
            duration_ms=result.duration_ms,
            details=result.details or {},
            display_order=result.display_order,
        )


class HealthCheckRunResponse(APIModel):
    id: uuid.UUID
    database_id: uuid.UUID
    database_name: str
    trigger_type: TriggerType
    execution_status: ExecutionStatus
    overall_status: HealthCheckStatus | None
    data_source: DataSource
    simulated: bool
    scenario_key: str | None
    summary: dict[str, Any] = Field(default_factory=dict)
    error_code: str | None
    error_message: str | None
    queued_at: datetime
    started_at: datetime | None
    finished_at: datetime | None
    duration_ms: int | None
    created_at: datetime
    results: list[HealthCheckResultResponse] = Field(default_factory=list)

    @classmethod
    def from_run(
        cls,
        run: HealthCheckRun,
        *,
        database_name: str,
        simulated: bool,
    ) -> "HealthCheckRunResponse":
        ordered_results = sorted(run.results, key=lambda item: (item.display_order, item.metric_key))
        return cls(
            id=run.id,
            database_id=run.database_id,
            database_name=database_name,
            trigger_type=run.trigger_type,  # type: ignore[arg-type]
            execution_status=run.execution_status,  # type: ignore[arg-type]
            overall_status=run.overall_status,  # type: ignore[arg-type]
            data_source=run.data_source,  # type: ignore[arg-type]
            simulated=simulated,
            scenario_key=run.scenario_key,
            summary=run.summary or {},
            error_code=run.error_code,
            error_message=run.error_message,
            queued_at=run.queued_at,
            started_at=run.started_at,
            finished_at=run.finished_at,
            duration_ms=run.duration_ms,
            created_at=run.created_at,
            results=[HealthCheckResultResponse.from_result(result) for result in ordered_results],
        )


class HealthCheckRunListResponse(APIModel):
    items: list[HealthCheckRunResponse]
    total: int
