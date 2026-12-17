from __future__ import annotations

import logging
import uuid
from datetime import datetime, timezone
from typing import Any

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.adapters import MockConnectionTester, PostgresConnectionTester
from app.adapters.base import ConnectionTestOutcome
from app.core.config import Settings
from app.core.credentials import (
    CredentialDecryptionError,
    CredentialEncryptionUnavailable,
    SecretReferenceUnavailable,
    decrypt_password,
    encrypt_password,
    resolve_secret_reference,
)
from app.core.errors import AppError
from app.core.policies import ConnectionPolicy, DestinationNotAllowedError
from app.db.models import DatabaseProfile
from app.repositories import DatabaseProfileRepository
from app.schemas.database import (
    ConnectionTestResponse,
    DatabaseListResponse,
    DatabaseProfileCreate,
    DatabaseProfileResponse,
    DatabaseProfileUpdate,
)

logger = logging.getLogger("app.databases")

# Fictional profiles seeded only when DEMO_MODE=true. Hosts use the reserved
# ".demo.internal" namespace and are never contacted: their test results come
# exclusively from MockConnectionTester.
DEMO_PROFILES: tuple[dict[str, Any], ...] = (
    {
        "name": "core-banking-prod",
        "environment": "production",
        "host": "mock-core-banking.demo.internal",
        "database_name": "core_banking",
        "username": "sentinel_ro",
        "owner_team": "Core Banking Platform",
        "description": "Simulated primary core banking profile used to demonstrate a healthy target.",
        "scenario_key": "healthy",
        "is_enabled": True,
    },
    {
        "name": "payments-uat",
        "environment": "uat",
        "host": "mock-payments-uat.demo.internal",
        "database_name": "payments",
        "username": "sentinel_ro",
        "owner_team": "Payments Engineering",
        "description": "Simulated UAT payments profile with high connection utilisation.",
        "scenario_key": "high_connection_utilization",
        "is_enabled": True,
    },
    {
        "name": "reporting-dev",
        "environment": "development",
        "host": "mock-reporting-dev.demo.internal",
        "database_name": "reporting",
        "username": "sentinel_ro",
        "owner_team": "Data Platform",
        "description": "Simulated reporting profile with inactive replication slots.",
        "scenario_key": "inactive_replication_slots",
        "is_enabled": True,
    },
    {
        "name": "cards-prod",
        "environment": "production",
        "host": "mock-cards-prod.demo.internal",
        "database_name": "cards",
        "username": "sentinel_ro",
        "owner_team": "Cards Platform",
        "description": "Simulated cards profile whose host is unreachable (simulated timeout).",
        "scenario_key": "unreachable",
        "is_enabled": True,
    },
    {
        "name": "analytics-uat",
        "environment": "uat",
        "host": "mock-analytics-uat.demo.internal",
        "database_name": "analytics",
        "username": "sentinel_ro",
        "owner_team": "Data Platform",
        "description": "Simulated analytics profile with insufficient monitoring privileges.",
        "scenario_key": "insufficient_privileges",
        "is_enabled": True,
    },
    {
        "name": "legacy-reports-dev",
        "environment": "development",
        "host": "mock-legacy-reports.demo.internal",
        "database_name": "legacy_reports",
        "username": "sentinel_ro",
        "owner_team": "Data Platform",
        "description": "Simulated development profile with monitoring disabled (paused).",
        "scenario_key": "long_running_queries",
        "is_enabled": False,
    },
)

_TARGET_FIELDS = ("host", "port", "database_name", "username", "tls_mode")


def _not_found() -> AppError:
    return AppError(
        status_code=404,
        code="database_not_found",
        title="Not Found",
        detail="Database profile not found.",
    )


def _policy_error(exc: DestinationNotAllowedError, *, field_prefix: str = "body.") -> AppError:
    return AppError(
        status_code=422,
        code="validation_error",
        title="Validation failed",
        detail="The request violates the outbound connection policy.",
        errors=[{"field": f"{field_prefix}{exc.field}", "message": exc.message, "type": "policy_denied"}],
    )


def _demo_read_only_error() -> AppError:
    return AppError(
        status_code=403,
        code="demo_profile_read_only",
        title="Forbidden",
        detail=(
            "Demo profiles are fictional, read-only samples. Disable DEMO_MODE to hide them, "
            "or register a live database profile to manage a real target."
        ),
    )


def _encryption_unavailable_error() -> AppError:
    return AppError(
        status_code=503,
        code="credential_encryption_unavailable",
        title="Service unavailable",
        detail=(
            "Credential encryption is not configured on the backend. Set CREDENTIAL_ENCRYPTION_KEY "
            "before storing passwords, or register the profile with an external secret reference."
        ),
    )


def _apply_outcome(profile: DatabaseProfile, outcome: ConnectionTestOutcome, checked_at: datetime) -> None:
    profile.connection_status = "CONNECTED" if outcome.success else "FAILED"
    profile.last_connection_checked_at = checked_at
    profile.last_connection_latency_ms = outcome.latency_ms
    profile.last_server_version = outcome.server_version
    profile.last_connection_error_code = outcome.error_code
    profile.last_connection_error_message = outcome.error_message


def _reset_connection_state(profile: DatabaseProfile) -> None:
    profile.connection_status = "UNKNOWN"
    profile.last_connection_checked_at = None
    profile.last_connection_latency_ms = None
    profile.last_server_version = None
    profile.last_connection_error_code = None
    profile.last_connection_error_message = None


async def ensure_demo_profiles(session: AsyncSession, settings: Settings) -> int:
    """Idempotently seed fictional demo profiles when DEMO_MODE is enabled."""

    if not settings.demo_mode:
        return 0
    repository = DatabaseProfileRepository(session)
    mock_tester = MockConnectionTester()
    created = 0
    for spec in DEMO_PROFILES:
        if await repository.find_active_mock_by_name(spec["name"]) is not None:
            continue
        profile = DatabaseProfile(
            name=spec["name"],
            environment=spec["environment"],
            host=spec["host"],
            port=5432,
            database_name=spec["database_name"],
            username=spec["username"],
            owner_team=spec["owner_team"],
            description=spec["description"],
            engine="postgresql",
            data_source="mock",
            scenario_key=spec["scenario_key"],
            tls_mode="prefer",
            is_enabled=spec["is_enabled"],
            last_status="UNKNOWN",
        )
        _apply_outcome(profile, mock_tester.test(profile), datetime.now(timezone.utc))
        await repository.add(profile)
        created += 1
    return created


async def list_profiles(
    session: AsyncSession,
    settings: Settings,
    *,
    search: str | None = None,
    environment: str | None = None,
    connection_status: str | None = None,
) -> DatabaseListResponse:
    repository = DatabaseProfileRepository(session)
    profiles = await repository.list_active(
        include_mock=settings.demo_mode,
        search=search,
        environment=environment,
        connection_status=connection_status,
    )
    items = [DatabaseProfileResponse.from_profile(profile) for profile in profiles]
    return DatabaseListResponse(
        items=items,
        total=len(items),
        demo_mode=settings.demo_mode,
        generated_at=datetime.now(timezone.utc),
    )


async def _get_visible_profile(
    session: AsyncSession, settings: Settings, profile_id: uuid.UUID
) -> DatabaseProfile:
    profile = await DatabaseProfileRepository(session).get_active(profile_id)
    if profile is None or (profile.data_source == "mock" and not settings.demo_mode):
        raise _not_found()
    return profile


async def get_profile(
    session: AsyncSession, settings: Settings, profile_id: uuid.UUID
) -> DatabaseProfileResponse:
    profile = await _get_visible_profile(session, settings, profile_id)
    return DatabaseProfileResponse.from_profile(profile)


def _validate_destination_or_raise(settings: Settings, host: str, port: int) -> None:
    try:
        ConnectionPolicy.from_settings(settings).validate_destination(host, port)
    except DestinationNotAllowedError as exc:
        raise _policy_error(exc) from exc


async def create_profile(
    session: AsyncSession, settings: Settings, payload: DatabaseProfileCreate
) -> DatabaseProfileResponse:
    _validate_destination_or_raise(settings, payload.host, payload.port)

    password_ciphertext: str | None = None
    secret_reference: str | None = payload.secret_reference
    if payload.password is not None:
        try:
            password_ciphertext = encrypt_password(settings, payload.password.get_secret_value())
        except CredentialEncryptionUnavailable as exc:
            raise _encryption_unavailable_error() from exc
        secret_reference = None

    repository = DatabaseProfileRepository(session)
    if await repository.find_active_by_name(payload.name) is not None:
        raise AppError(
            status_code=409,
            code="database_name_conflict",
            title="Conflict",
            detail=f"A database profile named '{payload.name}' already exists.",
        )
    if await repository.find_active_by_target(
        host=payload.host, port=payload.port, database_name=payload.database_name
    ) is not None:
        raise AppError(
            status_code=409,
            code="database_target_conflict",
            title="Conflict",
            detail=(
                f"A database profile for {payload.host}:{payload.port}/{payload.database_name} already exists."
            ),
        )

    profile = DatabaseProfile(
        name=payload.name,
        environment=payload.environment,
        host=payload.host,
        port=payload.port,
        database_name=payload.database_name,
        username=payload.username,
        password_ciphertext=password_ciphertext,
        secret_reference=secret_reference,
        owner_team=payload.owner_team,
        description=payload.description,
        engine="postgresql",
        data_source="live",
        scenario_key=None,
        tls_mode=payload.tls_mode,
        is_enabled=payload.is_enabled,
        last_status="UNKNOWN",
        connection_status="UNKNOWN",
    )
    try:
        await repository.add(profile)
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise AppError(
            status_code=409,
            code="database_conflict",
            title="Conflict",
            detail="A database profile with the same name or target already exists.",
        ) from exc
    await session.refresh(profile)
    return DatabaseProfileResponse.from_profile(profile)


async def update_profile(
    session: AsyncSession,
    settings: Settings,
    profile_id: uuid.UUID,
    payload: DatabaseProfileUpdate,
) -> DatabaseProfileResponse:
    profile = await _get_visible_profile(session, settings, profile_id)
    if profile.data_source == "mock":
        raise _demo_read_only_error()

    fields_set = payload.model_fields_set
    new_host = payload.host if "host" in fields_set and payload.host is not None else profile.host
    new_port = payload.port if "port" in fields_set and payload.port is not None else profile.port
    _validate_destination_or_raise(settings, new_host, new_port)

    new_password_ciphertext = profile.password_ciphertext
    new_secret_reference = profile.secret_reference
    credential_changed = False
    if payload.password is not None:
        try:
            new_password_ciphertext = encrypt_password(settings, payload.password.get_secret_value())
        except CredentialEncryptionUnavailable as exc:
            raise _encryption_unavailable_error() from exc
        new_secret_reference = None
        credential_changed = True
    elif payload.secret_reference is not None:
        new_password_ciphertext = None
        new_secret_reference = payload.secret_reference
        credential_changed = True

    repository = DatabaseProfileRepository(session)
    if "name" in fields_set and payload.name is not None and payload.name != profile.name:
        if await repository.find_active_by_name(payload.name, exclude_id=profile.id) is not None:
            raise AppError(
                status_code=409,
                code="database_name_conflict",
                title="Conflict",
                detail=f"A database profile named '{payload.name}' already exists.",
            )
    if await repository.find_active_by_target(
        host=new_host,
        port=new_port,
        database_name=payload.database_name if "database_name" in fields_set and payload.database_name is not None else profile.database_name,
        exclude_id=profile.id,
    ) is not None:
        raise AppError(
            status_code=409,
            code="database_target_conflict",
            title="Conflict",
            detail=f"A database profile for {new_host}:{new_port}/{payload.database_name or profile.database_name} already exists.",
        )

    destination_changed = any(
        field in fields_set and getattr(payload, field) != getattr(profile, field) for field in _TARGET_FIELDS
    )

    changes = payload.model_dump(exclude_unset=True, exclude={"password", "secret_reference"})
    for key, value in changes.items():
        setattr(profile, key, value)
    profile.password_ciphertext = new_password_ciphertext
    profile.secret_reference = new_secret_reference
    if destination_changed or credential_changed:
        _reset_connection_state(profile)
    profile.updated_at = datetime.now(timezone.utc)

    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise AppError(
            status_code=409,
            code="database_conflict",
            title="Conflict",
            detail="A database profile with the same name or target already exists.",
        ) from exc
    await session.refresh(profile)
    return DatabaseProfileResponse.from_profile(profile)


async def delete_profile(session: AsyncSession, settings: Settings, profile_id: uuid.UUID) -> None:
    profile = await _get_visible_profile(session, settings, profile_id)
    if profile.data_source == "mock":
        raise _demo_read_only_error()
    profile.archived_at = datetime.now(timezone.utc)
    profile.is_enabled = False
    profile.updated_at = datetime.now(timezone.utc)
    await session.commit()


async def _run_live_connection_test(
    profile: DatabaseProfile, settings: Settings
) -> ConnectionTestOutcome:
    password: str | None = None
    if profile.password_ciphertext is not None:
        try:
            password = decrypt_password(settings, profile.password_ciphertext)
        except CredentialEncryptionUnavailable:
            return ConnectionTestOutcome(
                success=False,
                latency_ms=1,
                error_code="credential_unavailable",
                error_message=(
                    "The stored password cannot be decrypted because CREDENTIAL_ENCRYPTION_KEY is not "
                    "configured on the backend. Restore the key or set a new password on this profile."
                ),
            )
        except CredentialDecryptionError:
            return ConnectionTestOutcome(
                success=False,
                latency_ms=1,
                error_code="credential_decryption_failed",
                error_message=(
                    "The stored password could not be decrypted with the current CREDENTIAL_ENCRYPTION_KEY. "
                    "Edit the profile and save the password again."
                ),
            )
    elif profile.secret_reference is not None:
        try:
            password = resolve_secret_reference(profile.secret_reference)
        except SecretReferenceUnavailable:
            return ConnectionTestOutcome(
                success=False,
                latency_ms=1,
                error_code="secret_unavailable",
                error_message=(
                    f"Secret reference '{profile.secret_reference}' could not be resolved. "
                    "Check that the referenced environment variable is set on the backend."
                ),
            )

    tester = PostgresConnectionTester(timeout_seconds=settings.connection_timeout_seconds)
    return await tester.test(profile, password=password)


async def test_profile_connection(
    session: AsyncSession, settings: Settings, profile_id: uuid.UUID
) -> ConnectionTestResponse:
    profile = await _get_visible_profile(session, settings, profile_id)

    if profile.data_source == "mock":
        outcome = MockConnectionTester().test(profile)
    else:
        try:
            ConnectionPolicy.from_settings(settings).validate_destination(profile.host, profile.port)
        except DestinationNotAllowedError as exc:
            raise AppError(
                status_code=403,
                code="destination_not_allowed",
                title="Forbidden",
                detail=exc.message,
            ) from exc
        outcome = await _run_live_connection_test(profile, settings)

    tested_at = datetime.now(timezone.utc)
    _apply_outcome(profile, outcome, tested_at)
    profile.updated_at = tested_at
    await session.commit()
    await session.refresh(profile)

    logger.info(
        "database.connection_tested",
        extra={
            "event": "database.connection_tested",
            "profileId": str(profile.id),
            "dataSource": profile.data_source,
            "simulated": profile.data_source == "mock",
            "success": outcome.success,
            "errorCode": outcome.error_code,
            "latencyMs": outcome.latency_ms,
        },
    )

    return ConnectionTestResponse(
        profile_id=profile.id,
        success=outcome.success,
        latency_ms=outcome.latency_ms,
        server_version=outcome.server_version,
        error_code=outcome.error_code,
        error_message=outcome.error_message,
        data_source=profile.data_source,
        simulated=profile.data_source == "mock",
        tested_at=tested_at,
    )
