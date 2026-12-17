from __future__ import annotations

from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, Float, Integer, SmallInteger, text
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.sql import func

from app.db.base import Base


class AppSetting(Base):
    """Singleton row (id = 1) holding monitoring defaults and thresholds."""

    __tablename__ = "app_settings"
    __table_args__ = (
        CheckConstraint("id = 1", name="ck_app_settings_singleton"),
        CheckConstraint(
            "default_check_interval_seconds BETWEEN 60 AND 3600",
            name="ck_app_settings_default_check_interval",
        ),
        CheckConstraint(
            "connection_warn_pct >= 0 AND connection_critical_pct <= 100 "
            "AND connection_warn_pct < connection_critical_pct",
            name="ck_app_settings_connection_thresholds",
        ),
        CheckConstraint(
            "latency_warn_ms >= 0 AND latency_warn_ms < latency_critical_ms",
            name="ck_app_settings_latency_thresholds",
        ),
        CheckConstraint(
            "long_query_warn_seconds >= 1 AND long_query_warn_seconds < long_query_critical_seconds",
            name="ck_app_settings_long_query_thresholds",
        ),
        CheckConstraint(
            "storage_warn_pct >= 0 AND storage_critical_pct <= 100 "
            "AND storage_warn_pct < storage_critical_pct",
            name="ck_app_settings_storage_thresholds",
        ),
        CheckConstraint(
            "replication_lag_warn_seconds >= 1 "
            "AND replication_lag_warn_seconds < replication_lag_critical_seconds",
            name="ck_app_settings_replication_thresholds",
        ),
        CheckConstraint("retention_days BETWEEN 7 AND 365", name="ck_app_settings_retention_days"),
        CheckConstraint("worker_concurrency BETWEEN 1 AND 20", name="ck_app_settings_worker_concurrency"),
        CheckConstraint("stuck_run_timeout_seconds BETWEEN 30 AND 1800", name="ck_app_settings_stuck_timeout"),
    )

    id: Mapped[int] = mapped_column(SmallInteger, primary_key=True, default=1, server_default=text("1"))
    default_check_interval_seconds: Mapped[int] = mapped_column(
        Integer, nullable=False, default=300, server_default=text("300")
    )
    connection_warn_pct: Mapped[float] = mapped_column(
        Float, nullable=False, default=75.0, server_default=text("75")
    )
    connection_critical_pct: Mapped[float] = mapped_column(
        Float, nullable=False, default=90.0, server_default=text("90")
    )
    latency_warn_ms: Mapped[int] = mapped_column(Integer, nullable=False, default=250, server_default=text("250"))
    latency_critical_ms: Mapped[int] = mapped_column(
        Integer, nullable=False, default=1000, server_default=text("1000")
    )
    long_query_warn_seconds: Mapped[int] = mapped_column(
        Integer, nullable=False, default=300, server_default=text("300")
    )
    long_query_critical_seconds: Mapped[int] = mapped_column(
        Integer, nullable=False, default=900, server_default=text("900")
    )
    storage_warn_pct: Mapped[float] = mapped_column(Float, nullable=False, default=80.0, server_default=text("80"))
    storage_critical_pct: Mapped[float] = mapped_column(
        Float, nullable=False, default=90.0, server_default=text("90")
    )
    replication_lag_warn_seconds: Mapped[int] = mapped_column(
        Integer, nullable=False, default=30, server_default=text("30")
    )
    replication_lag_critical_seconds: Mapped[int] = mapped_column(
        Integer, nullable=False, default=120, server_default=text("120")
    )
    retention_days: Mapped[int] = mapped_column(Integer, nullable=False, default=30, server_default=text("30"))
    worker_concurrency: Mapped[int] = mapped_column(Integer, nullable=False, default=5, server_default=text("5"))
    stuck_run_timeout_seconds: Mapped[int] = mapped_column(
        Integer, nullable=False, default=120, server_default=text("120")
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )
