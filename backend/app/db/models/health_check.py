from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.sql import func

from app.db.base import Base

HEALTH_STATUS_SQL = "'HEALTHY', 'WARNING', 'CRITICAL', 'UNKNOWN', 'NOT_APPLICABLE'"
EXECUTION_STATUSES = ("QUEUED", "RUNNING", "SUCCEEDED", "FAILED", "CANCELLED")


class HealthCheckRun(Base):
    __tablename__ = "health_check_runs"
    __table_args__ = (
        CheckConstraint("trigger_type IN ('scheduled', 'manual')", name="ck_health_check_runs_trigger_type"),
        CheckConstraint(
            "execution_status IN ('QUEUED', 'RUNNING', 'SUCCEEDED', 'FAILED', 'CANCELLED')",
            name="ck_health_check_runs_execution_status",
        ),
        CheckConstraint(
            f"overall_status IN ({HEALTH_STATUS_SQL})",
            name="ck_health_check_runs_overall_status",
        ),
        CheckConstraint("data_source IN ('mock', 'live')", name="ck_health_check_runs_data_source"),
        Index("ix_health_check_runs_database_finished", "database_id", "finished_at"),
        Index("ix_health_check_runs_status_finished", "overall_status", "finished_at"),
        Index(
            "uq_health_check_runs_active_database",
            "database_id",
            unique=True,
            postgresql_where=text("execution_status IN ('QUEUED', 'RUNNING')"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4, server_default=text("gen_random_uuid()")
    )
    database_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("database_profiles.id", ondelete="RESTRICT", name="fk_health_check_runs_database_id"),
        nullable=False,
    )
    trigger_type: Mapped[str] = mapped_column(String(16), nullable=False)
    execution_status: Mapped[str] = mapped_column(String(16), nullable=False)
    overall_status: Mapped[str | None] = mapped_column(String(20))
    data_source: Mapped[str] = mapped_column(String(16), nullable=False, default="mock", server_default=text("'mock'"))
    scenario_key: Mapped[str | None] = mapped_column(String(64))
    summary: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb")
    )
    error_code: Mapped[str | None] = mapped_column(String(64))
    error_message: Mapped[str | None] = mapped_column(String(500))
    queued_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    duration_ms: Mapped[int | None] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    database: Mapped["DatabaseProfile"] = relationship(back_populates="runs")
    results: Mapped[list["HealthCheckResult"]] = relationship(
        back_populates="run",
        cascade="all, delete-orphan",
        order_by="HealthCheckResult.display_order",
    )


class HealthCheckResult(Base):
    __tablename__ = "health_check_results"
    __table_args__ = (
        UniqueConstraint("run_id", "metric_key", name="uq_health_check_results_run_metric"),
        CheckConstraint(f"status IN ({HEALTH_STATUS_SQL})", name="ck_health_check_results_status"),
        Index("ix_health_check_results_run_id", "run_id"),
        Index("ix_health_check_results_metric_key", "metric_key"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4, server_default=text("gen_random_uuid()")
    )
    run_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("health_check_runs.id", ondelete="CASCADE", name="fk_health_check_results_run_id"),
        nullable=False,
    )
    metric_key: Mapped[str] = mapped_column(String(64), nullable=False)
    category: Mapped[str] = mapped_column(String(32), nullable=False)
    label: Mapped[str] = mapped_column(String(120), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    value_numeric: Mapped[float | None] = mapped_column(Float)
    value_text: Mapped[str | None] = mapped_column(Text)
    unit: Mapped[str | None] = mapped_column(String(24))
    threshold_warning: Mapped[float | None] = mapped_column(Float)
    threshold_critical: Mapped[float | None] = mapped_column(Float)
    reason_code: Mapped[str | None] = mapped_column(String(64))
    reason_message: Mapped[str | None] = mapped_column(Text)
    description: Mapped[str | None] = mapped_column(Text)
    recommendation: Mapped[str | None] = mapped_column(Text)
    expected_threshold: Mapped[str | None] = mapped_column(Text)
    executed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    duration_ms: Mapped[int | None] = mapped_column(Integer)
    details: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb")
    )
    display_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default=text("0"))

    run: Mapped["HealthCheckRun"] = relationship(back_populates="results")
