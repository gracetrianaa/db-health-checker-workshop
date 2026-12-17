from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import Boolean, CheckConstraint, DateTime, Index, Integer, String, Text, text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.sql import func

from app.db.base import Base

HEALTH_STATUSES = ("HEALTHY", "WARNING", "CRITICAL", "UNKNOWN", "NOT_APPLICABLE")
ENVIRONMENTS = ("production", "uat", "development")
TLS_MODES = ("disable", "prefer", "require", "verify-full")
CONNECTION_STATUSES = ("UNKNOWN", "CONNECTED", "FAILED")
DATA_SOURCES = ("mock", "live")


class DatabaseProfile(Base):
    """A PostgreSQL database profile registered in the inventory.

    ``data_source = 'mock'`` marks fictional demo profiles: they never hold
    credentials and are never contacted over the network. Only ``live``
    profiles can store an encrypted password or an external secret reference.
    """

    __tablename__ = "database_profiles"
    __table_args__ = (
        CheckConstraint(
            "environment IN ('production', 'uat', 'development')",
            name="ck_database_profiles_environment",
        ),
        CheckConstraint("engine = 'postgresql'", name="ck_database_profiles_engine"),
        CheckConstraint("data_source IN ('mock', 'live')", name="ck_database_profiles_data_source"),
        CheckConstraint("port BETWEEN 1 AND 65535", name="ck_database_profiles_port"),
        CheckConstraint(
            "tls_mode IN ('disable', 'prefer', 'require', 'verify-full')",
            name="ck_database_profiles_tls_mode",
        ),
        CheckConstraint(
            "connection_status IN ('UNKNOWN', 'CONNECTED', 'FAILED')",
            name="ck_database_profiles_connection_status",
        ),
        CheckConstraint(
            "check_interval_seconds IS NULL OR check_interval_seconds BETWEEN 60 AND 3600",
            name="ck_database_profiles_check_interval",
        ),
        CheckConstraint(
            "last_status IN ('HEALTHY', 'WARNING', 'CRITICAL', 'UNKNOWN', 'NOT_APPLICABLE')",
            name="ck_database_profiles_last_status",
        ),
        CheckConstraint(
            "password_ciphertext IS NULL OR secret_reference IS NULL",
            name="ck_database_profiles_credential_exclusive",
        ),
        CheckConstraint(
            "data_source = 'mock' OR password_ciphertext IS NOT NULL OR secret_reference IS NOT NULL",
            name="ck_database_profiles_live_credential",
        ),
        Index(
            "uq_database_profiles_active_name",
            "name",
            unique=True,
            postgresql_where=text("archived_at IS NULL"),
        ),
        Index(
            "uq_database_profiles_active_target",
            "host",
            "port",
            "database_name",
            unique=True,
            postgresql_where=text("archived_at IS NULL"),
        ),
        Index(
            "ix_database_profiles_due",
            "next_check_at",
            postgresql_where=text("is_enabled AND archived_at IS NULL"),
        ),
        Index("ix_database_profiles_archive_status", "archived_at", "last_status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4, server_default=text("gen_random_uuid()")
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    environment: Mapped[str] = mapped_column(String(24), nullable=False)
    owner_team: Mapped[str | None] = mapped_column(String(120))
    description: Mapped[str | None] = mapped_column(Text)

    engine: Mapped[str] = mapped_column(String(24), nullable=False, default="postgresql", server_default=text("'postgresql'"))
    data_source: Mapped[str] = mapped_column(String(16), nullable=False, default="mock", server_default=text("'mock'"))
    scenario_key: Mapped[str | None] = mapped_column(String(64))

    host: Mapped[str] = mapped_column(String(255), nullable=False)
    port: Mapped[int] = mapped_column(Integer, nullable=False, default=5432, server_default=text("5432"))
    database_name: Mapped[str] = mapped_column(String(128), nullable=False)
    username: Mapped[str] = mapped_column(String(128), nullable=False)
    password_ciphertext: Mapped[str | None] = mapped_column(Text)
    secret_reference: Mapped[str | None] = mapped_column(String(255))
    tls_mode: Mapped[str] = mapped_column(String(16), nullable=False, default="prefer", server_default=text("'prefer'"))

    connection_status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="UNKNOWN", server_default=text("'UNKNOWN'")
    )
    last_connection_checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_connection_latency_ms: Mapped[int | None] = mapped_column(Integer)
    last_server_version: Mapped[str | None] = mapped_column(String(255))
    last_connection_error_code: Mapped[str | None] = mapped_column(String(64))
    last_connection_error_message: Mapped[str | None] = mapped_column(String(500))

    check_interval_seconds: Mapped[int | None] = mapped_column(Integer)
    is_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default=text("true"))
    next_check_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="UNKNOWN", server_default=text("'UNKNOWN'")
    )
    last_checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )

    runs: Mapped[list["HealthCheckRun"]] = relationship(back_populates="database")
