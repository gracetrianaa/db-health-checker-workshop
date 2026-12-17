from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import Field, SecretStr, field_validator, model_validator

from app.core.credentials import validate_secret_reference
from app.core.policies import normalize_host
from app.db.models import DatabaseProfile
from app.schemas.common import APIModel

DatabaseEnvironment = Literal["production", "uat", "development"]
TlsMode = Literal["disable", "prefer", "require", "verify-full"]
ConnectionStatus = Literal["UNKNOWN", "CONNECTED", "FAILED"]
DataSource = Literal["mock", "live"]
CredentialType = Literal["password", "secret_reference", "none"]
HealthStatus = Literal["HEALTHY", "WARNING", "CRITICAL", "UNKNOWN", "NOT_APPLICABLE"]


def _clean_text(value: str, *, field_label: str, max_length: int) -> str:
    cleaned = value.strip()
    if not cleaned:
        raise ValueError(f"{field_label} is required.")
    if len(cleaned) > max_length:
        raise ValueError(f"{field_label} must be at most {max_length} characters.")
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in cleaned):
        raise ValueError(f"{field_label} must not contain control characters.")
    return cleaned


def _validate_profile_name(value: str) -> str:
    return _clean_text(value, field_label="Database name", max_length=120)


def _validate_host(value: str) -> str:
    return normalize_host(value)


def _validate_database_name(value: str) -> str:
    cleaned = _clean_text(value, field_label="Target database name", max_length=128)
    if any(ch.isspace() for ch in cleaned):
        raise ValueError("Target database name must not contain whitespace.")
    return cleaned


def _validate_username(value: str) -> str:
    cleaned = _clean_text(value, field_label="Username", max_length=128)
    if any(ch.isspace() for ch in cleaned):
        raise ValueError("Username must not contain whitespace.")
    return cleaned


def _validate_owner_team(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = value.strip()
    if not cleaned:
        return None
    if len(cleaned) > 120:
        raise ValueError("Owner / responsible team must be at most 120 characters.")
    if any(ord(ch) < 32 and ch not in "\n\t" or ord(ch) == 127 for ch in cleaned):
        raise ValueError("Owner / responsible team contains unsupported characters.")
    return cleaned


def _validate_description(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = value.strip()
    if not cleaned:
        return None
    if len(cleaned) > 2000:
        raise ValueError("Description must be at most 2000 characters.")
    if any(ord(ch) < 32 and ch not in "\n\t" or ord(ch) == 127 for ch in cleaned):
        raise ValueError("Description contains unsupported characters.")
    return cleaned


def _validate_secret_reference(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = value.strip()
    if not cleaned:
        return None
    if len(cleaned) > 255:
        raise ValueError("Secret reference must be at most 255 characters.")
    return validate_secret_reference(cleaned)


def _validate_password(value: SecretStr | None) -> SecretStr | None:
    if value is not None and value.get_secret_value() == "":
        raise ValueError("Password must not be empty when provided.")
    return value


class DatabaseProfileCreate(APIModel):
    name: str = Field(min_length=1, max_length=120)
    environment: DatabaseEnvironment = "development"
    host: str = Field(min_length=1, max_length=255)
    port: int = Field(default=5432, ge=1, le=65535)
    database_name: str = Field(min_length=1, max_length=128)
    username: str = Field(min_length=1, max_length=128)
    password: SecretStr | None = Field(default=None, max_length=1024)
    secret_reference: str | None = Field(default=None, max_length=255)
    owner_team: str | None = Field(default=None, max_length=120)
    description: str | None = Field(default=None, max_length=2000)
    tls_mode: TlsMode = "prefer"
    is_enabled: bool = True

    _validate_name = field_validator("name")(_validate_profile_name)
    _validate_host_value = field_validator("host")(_validate_host)
    _validate_db_name = field_validator("database_name")(_validate_database_name)
    _validate_user = field_validator("username")(_validate_username)
    _validate_owner = field_validator("owner_team")(_validate_owner_team)
    _validate_description_value = field_validator("description")(_validate_description)
    _validate_secret = field_validator("secret_reference")(_validate_secret_reference)
    _validate_password_value = field_validator("password")(_validate_password)

    @model_validator(mode="after")
    def validate_credential(self) -> "DatabaseProfileCreate":
        if (self.password is None) == (self.secret_reference is None):
            raise ValueError(
                "Provide exactly one credential: a password or an external secret reference "
                "(env:VARIABLE_NAME)."
            )
        return self


class DatabaseProfileUpdate(APIModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    environment: DatabaseEnvironment | None = None
    host: str | None = Field(default=None, min_length=1, max_length=255)
    port: int | None = Field(default=None, ge=1, le=65535)
    database_name: str | None = Field(default=None, min_length=1, max_length=128)
    username: str | None = Field(default=None, min_length=1, max_length=128)
    password: SecretStr | None = Field(default=None, max_length=1024)
    secret_reference: str | None = Field(default=None, max_length=255)
    owner_team: str | None = Field(default=None, max_length=120)
    description: str | None = Field(default=None, max_length=2000)
    tls_mode: TlsMode | None = None
    is_enabled: bool | None = None

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str | None) -> str | None:
        return _validate_profile_name(value) if value is not None else None

    @field_validator("host")
    @classmethod
    def validate_host(cls, value: str | None) -> str | None:
        return _validate_host(value) if value is not None else None

    @field_validator("database_name")
    @classmethod
    def validate_database_name(cls, value: str | None) -> str | None:
        return _validate_database_name(value) if value is not None else None

    @field_validator("username")
    @classmethod
    def validate_username(cls, value: str | None) -> str | None:
        return _validate_username(value) if value is not None else None

    @field_validator("owner_team")
    @classmethod
    def validate_owner_team(cls, value: str | None) -> str | None:
        return _validate_owner_team(value)

    @field_validator("description")
    @classmethod
    def validate_description(cls, value: str | None) -> str | None:
        return _validate_description(value)

    @field_validator("secret_reference")
    @classmethod
    def validate_secret_reference(cls, value: str | None) -> str | None:
        cleaned = _validate_secret_reference(value)
        if value is not None and cleaned is None:
            raise ValueError("Secret reference must not be empty.")
        return cleaned

    @field_validator("password")
    @classmethod
    def validate_password(cls, value: SecretStr | None) -> SecretStr | None:
        return _validate_password(value)

    @model_validator(mode="after")
    def validate_update(self) -> "DatabaseProfileUpdate":
        if not self.model_fields_set:
            raise ValueError("Provide at least one field to update.")
        non_nullable = (
            "name",
            "environment",
            "host",
            "port",
            "database_name",
            "username",
            "tls_mode",
            "is_enabled",
            "password",
            "secret_reference",
        )
        for field in non_nullable:
            if field in self.model_fields_set and getattr(self, field) is None:
                raise ValueError(f"'{field}' cannot be null.")
        if self.password is not None and self.secret_reference is not None:
            raise ValueError("Provide either a password or an external secret reference, not both.")
        return self


class DatabaseProfileResponse(APIModel):
    id: uuid.UUID
    name: str
    environment: DatabaseEnvironment
    host: str
    port: int
    database_name: str
    username: str
    engine: Literal["postgresql"] = "postgresql"
    data_source: DataSource
    scenario_key: str | None
    owner_team: str | None
    description: str | None
    tls_mode: TlsMode
    is_enabled: bool
    has_password: bool
    secret_reference: str | None
    credential_type: CredentialType
    connection_status: ConnectionStatus
    last_connection_checked_at: datetime | None
    last_connection_latency_ms: int | None
    last_server_version: str | None
    last_connection_error_code: str | None
    last_connection_error_message: str | None
    last_status: HealthStatus
    last_checked_at: datetime | None
    is_demo: bool
    is_read_only: bool
    created_at: datetime
    updated_at: datetime

    @classmethod
    def from_profile(cls, profile: DatabaseProfile) -> "DatabaseProfileResponse":
        if profile.password_ciphertext is not None:
            credential_type: CredentialType = "password"
        elif profile.secret_reference is not None:
            credential_type = "secret_reference"
        else:
            credential_type = "none"
        is_demo = profile.data_source == "mock"
        return cls(
            id=profile.id,
            name=profile.name,
            environment=profile.environment,
            host=profile.host,
            port=profile.port,
            database_name=profile.database_name,
            username=profile.username,
            engine="postgresql",
            data_source=profile.data_source,
            scenario_key=profile.scenario_key,
            owner_team=profile.owner_team,
            description=profile.description,
            tls_mode=profile.tls_mode,
            is_enabled=profile.is_enabled,
            has_password=profile.password_ciphertext is not None,
            secret_reference=profile.secret_reference,
            credential_type=credential_type,
            connection_status=profile.connection_status,
            last_connection_checked_at=profile.last_connection_checked_at,
            last_connection_latency_ms=profile.last_connection_latency_ms,
            last_server_version=profile.last_server_version,
            last_connection_error_code=profile.last_connection_error_code,
            last_connection_error_message=profile.last_connection_error_message,
            last_status=profile.last_status,  # type: ignore[arg-type]
            last_checked_at=profile.last_checked_at,
            is_demo=is_demo,
            is_read_only=is_demo,
            created_at=profile.created_at,
            updated_at=profile.updated_at,
        )


class DatabaseListResponse(APIModel):
    items: list[DatabaseProfileResponse]
    total: int
    demo_mode: bool
    generated_at: datetime


class ConnectionTestResponse(APIModel):
    profile_id: uuid.UUID
    success: bool
    latency_ms: int
    server_version: str | None
    error_code: str | None
    error_message: str | None
    data_source: DataSource
    simulated: bool
    tested_at: datetime
