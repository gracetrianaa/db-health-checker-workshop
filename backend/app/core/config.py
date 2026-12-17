from __future__ import annotations

from functools import lru_cache
from typing import Literal

from cryptography.fernet import Fernet
from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import URL, make_url

Environment = Literal["development", "test", "staging", "production"]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    app_name: str = "DB Sentinel API"
    app_version: str = "0.3.0"
    app_env: Environment = "development"
    api_prefix: str = "/api"
    log_level: str = "INFO"
    docs_enabled: bool = True
    cors_origins: str = "http://localhost:5173,http://localhost:8080"

    postgres_host: str = "localhost"
    postgres_port: int = Field(default=5432, ge=1, le=65535)
    postgres_user: str = "sentinel"
    postgres_password: SecretStr | None = None
    postgres_db: str = "db_sentinel"
    database_url: SecretStr | None = None

    # DEMO_MODE seeds clearly labelled, fictional "mock" database profiles.
    demo_mode: bool = False

    # Symmetric key (urlsafe base64, 32 bytes) used to encrypt stored profile passwords.
    credential_encryption_key: SecretStr | None = None

    # Outbound connection policy applied to live profile registration and Test Connection.
    allowed_database_hosts: str = "localhost,127.0.0.1,::1"
    allowed_database_ports: str = "5432"
    connection_timeout_seconds: float = Field(default=5.0, ge=1.0, le=30.0)

    # Health check engine: statement timeout, thresholds, and WAL retention limits.
    health_check_statement_timeout_ms: int = Field(default=5000, ge=100, le=60000)
    connection_utilization_warn_pct: float = Field(default=70.0, ge=0.0, le=100.0)
    connection_utilization_critical_pct: float = Field(default=85.0, ge=0.0, le=100.0)
    long_running_query_warn_seconds: float = Field(default=60.0, ge=1.0, le=86400.0)
    long_running_query_critical_seconds: float = Field(default=300.0, ge=1.0, le=86400.0)
    blocking_session_critical_seconds: float = Field(default=300.0, ge=1.0, le=86400.0)
    replication_lag_warn_seconds: float = Field(default=30.0, ge=1.0, le=86400.0)
    replication_lag_critical_seconds: float = Field(default=120.0, ge=1.0, le=86400.0)
    replication_wal_retention_warn_bytes: int = Field(default=1024**3, ge=1)
    replication_wal_retention_critical_bytes: int = Field(default=5 * 1024**3, ge=1)

    @field_validator("log_level")
    @classmethod
    def validate_log_level(cls, value: str) -> str:
        allowed = {"CRITICAL", "ERROR", "WARNING", "INFO", "DEBUG"}
        normalized = value.upper()
        if normalized not in allowed:
            raise ValueError(f"LOG_LEVEL must be one of {', '.join(sorted(allowed))}")
        return normalized

    @field_validator("api_prefix")
    @classmethod
    def validate_api_prefix(cls, value: str) -> str:
        normalized = value.strip().rstrip("/")
        if not normalized.startswith("/"):
            raise ValueError("API_PREFIX must start with '/'")
        return normalized

    @field_validator("credential_encryption_key", mode="before")
    @classmethod
    def validate_encryption_key(cls, value: object) -> object:
        if value is None:
            return None
        raw = value.get_secret_value() if isinstance(value, SecretStr) else str(value)
        raw = raw.strip()
        if not raw:
            return None
        try:
            Fernet(raw.encode("ascii"))
        except (ValueError, TypeError) as exc:
            raise ValueError(
                "CREDENTIAL_ENCRYPTION_KEY must be a valid Fernet key. Generate one with: "
                "python -c \"from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())\""
            ) from exc
        return raw

    @model_validator(mode="after")
    def validate_database_credentials(self) -> "Settings":
        if self.database_url is None and self.postgres_password is None:
            raise ValueError(
                "Set POSTGRES_PASSWORD (and the other POSTGRES_* variables) or DATABASE_URL"
            )
        return self

    @model_validator(mode="after")
    def validate_health_check_thresholds(self) -> "Settings":
        pairs = (
            (
                "CONNECTION_UTILIZATION_WARN_PCT",
                self.connection_utilization_warn_pct,
                "CONNECTION_UTILIZATION_CRITICAL_PCT",
                self.connection_utilization_critical_pct,
            ),
            (
                "LONG_RUNNING_QUERY_WARN_SECONDS",
                self.long_running_query_warn_seconds,
                "LONG_RUNNING_QUERY_CRITICAL_SECONDS",
                self.long_running_query_critical_seconds,
            ),
            (
                "REPLICATION_LAG_WARN_SECONDS",
                self.replication_lag_warn_seconds,
                "REPLICATION_LAG_CRITICAL_SECONDS",
                self.replication_lag_critical_seconds,
            ),
            (
                "REPLICATION_WAL_RETENTION_WARN_BYTES",
                self.replication_wal_retention_warn_bytes,
                "REPLICATION_WAL_RETENTION_CRITICAL_BYTES",
                self.replication_wal_retention_critical_bytes,
            ),
        )
        for warn_name, warn_value, critical_name, critical_value in pairs:
            if warn_value >= critical_value:
                raise ValueError(f"{warn_name} must be lower than {critical_name}")
        return self

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def sqlalchemy_url(self) -> URL:
        if self.database_url is not None:
            url = make_url(self.database_url.get_secret_value())
            if url.drivername in {"postgresql", "postgres"}:
                url = url.set(drivername="postgresql+psycopg")
            return url

        assert self.postgres_password is not None
        return URL.create(
            drivername="postgresql+psycopg",
            username=self.postgres_user,
            password=self.postgres_password.get_secret_value(),
            host=self.postgres_host,
            port=self.postgres_port,
            database=self.postgres_db,
        )


@lru_cache
def get_settings() -> Settings:
    return Settings()
