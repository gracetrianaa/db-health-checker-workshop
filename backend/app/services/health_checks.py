from __future__ import annotations

import logging
import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.credentials import (
    CredentialDecryptionError,
    CredentialEncryptionUnavailable,
    SecretReferenceUnavailable,
    decrypt_password,
    resolve_secret_reference,
)
from app.core.errors import AppError
from app.core.policies import ConnectionPolicy, DestinationNotAllowedError
from app.db.models import DatabaseProfile, HealthCheckResult, HealthCheckRun
from app.health.engine import HealthCheckEngine
from app.health.errors import shorten
from app.health.models import HealthRunOutcome
from app.repositories import DatabaseProfileRepository, HealthCheckRepository
from app.schemas.health_check import HealthCheckRunListResponse, HealthCheckRunResponse

logger = logging.getLogger("app.health_checks")

_CONNECTIVITY_KEY = "connectivity"


def _profile_not_found() -> AppError:
    return AppError(
        status_code=404,
        code="database_not_found",
        title="Not Found",
        detail="Database profile not found.",
    )


def _run_not_found() -> AppError:
    return AppError(
        status_code=404,
        code="health_check_not_found",
        title="Not Found",
        detail="Health check run not found.",
    )


def _profile_disabled(profile: DatabaseProfile) -> AppError:
    return AppError(
        status_code=409,
        code="database_disabled",
        title="Conflict",
        detail=(
            f"Database profile '{profile.name}' is disabled (monitoring paused). "
            "Enable the profile before running a health check."
        ),
    )


async def _get_visible_profile(
    session: AsyncSession, settings: Settings, profile_id: uuid.UUID
) -> DatabaseProfile:
    profile = await DatabaseProfileRepository(session).get_active(profile_id)
    if profile is None or (profile.data_source == "mock" and not settings.demo_mode):
        raise _profile_not_found()
    return profile


def _resolve_password(
    profile: DatabaseProfile, settings: Settings
) -> tuple[str | None, tuple[str, str] | None]:
    """Resolve the live credential, returning a preflight error instead of raising."""

    if profile.password_ciphertext is not None:
        try:
            return decrypt_password(settings, profile.password_ciphertext), None
        except CredentialEncryptionUnavailable:
            return None, (
                "credential_unavailable",
                (
                    "The stored password cannot be decrypted because CREDENTIAL_ENCRYPTION_KEY is not "
                    "configured on the backend. Restore the key or set a new password on this profile."
                ),
            )
        except CredentialDecryptionError:
            return None, (
                "credential_decryption_failed",
                (
                    "The stored password could not be decrypted with the current CREDENTIAL_ENCRYPTION_KEY. "
                    "Edit the profile and save the password again."
                ),
            )
    if profile.secret_reference is not None:
        try:
            return resolve_secret_reference(profile.secret_reference), None
        except SecretReferenceUnavailable:
            return None, (
                "secret_unavailable",
                (
                    f"Secret reference '{profile.secret_reference}' could not be resolved. "
                    "Check that the referenced environment variable is set on the backend."
                ),
            )
    return None, (
        "credential_unavailable",
        "No credential is stored for this database profile. Edit the profile and save a credential.",
    )


def _apply_connectivity_outcome(profile: DatabaseProfile, outcome: HealthRunOutcome) -> None:
    connectivity = next(
        (result for result in outcome.results if result.key == _CONNECTIVITY_KEY),
        None,
    )
    if connectivity is None:
        return
    checked_at = connectivity.executed_at
    profile.last_connection_checked_at = checked_at
    if connectivity.status == "HEALTHY":
        profile.connection_status = "CONNECTED"
        latency = connectivity.details.get("latencyMs")
        profile.last_connection_latency_ms = int(latency) if isinstance(latency, (int, float)) else None
        version_string = connectivity.details.get("versionString") or connectivity.details.get("serverVersion")
        profile.last_server_version = (
            shorten(str(version_string), 255) if version_string is not None else None
        )
        profile.last_connection_error_code = None
        profile.last_connection_error_message = None
    else:
        profile.connection_status = "FAILED"
        latency = connectivity.details.get("latencyMs")
        profile.last_connection_latency_ms = int(latency) if isinstance(latency, (int, float)) else None
        profile.last_server_version = None
        profile.last_connection_error_code = connectivity.error_code
        profile.last_connection_error_message = (
            shorten(connectivity.error_details, 500) if connectivity.error_details else None
        )


async def run_manual_health_check(
    session: AsyncSession,
    settings: Settings,
    profile_id: uuid.UUID,
    *,
    engine: HealthCheckEngine | None = None,
) -> HealthCheckRunResponse:
    profile = await _get_visible_profile(session, settings, profile_id)
    if not profile.is_enabled:
        raise _profile_disabled(profile)

    password: str | None = None
    preflight_error: tuple[str, str] | None = None
    if profile.data_source == "live":
        try:
            ConnectionPolicy.from_settings(settings).validate_destination(profile.host, profile.port)
        except DestinationNotAllowedError as exc:
            raise AppError(
                status_code=403,
                code="destination_not_allowed",
                title="Forbidden",
                detail=exc.message,
            ) from exc
        password, preflight_error = _resolve_password(profile, settings)

    engine = engine or HealthCheckEngine(settings)
    outcome = await engine.run(profile, password=password, preflight_error=preflight_error)

    run = HealthCheckRun(
        database_id=profile.id,
        trigger_type="manual",
        execution_status=outcome.execution_status,
        overall_status=outcome.overall_status,
        data_source=profile.data_source,
        scenario_key=profile.scenario_key,
        summary=outcome.summary,
        error_code=None,
        error_message=None,
        queued_at=outcome.started_at,
        started_at=outcome.started_at,
        finished_at=outcome.finished_at,
        duration_ms=outcome.duration_ms,
    )
    run.results = [
        HealthCheckResult(
            metric_key=result.key,
            category=result.category,
            label=result.name,
            status=result.status,
            value_numeric=result.value_numeric,
            value_text=result.actual_value,
            unit=result.unit,
            threshold_warning=result.threshold_warning,
            threshold_critical=result.threshold_critical,
            reason_code=result.error_code,
            reason_message=result.error_details,
            description=result.description,
            recommendation=result.recommendation,
            expected_threshold=result.expected_threshold,
            executed_at=result.executed_at,
            duration_ms=result.duration_ms,
            details=result.details,
            display_order=result.display_order,
        )
        for result in outcome.results
    ]

    repository = HealthCheckRepository(session)
    try:
        await repository.add_run(run)
        profile.last_status = outcome.overall_status
        profile.last_checked_at = outcome.finished_at
        profile.updated_at = outcome.finished_at
        _apply_connectivity_outcome(profile, outcome)
        await session.commit()
    except Exception:
        await session.rollback()
        raise
    reloaded = await repository.get_run(run.id, database_id=profile.id)
    assert reloaded is not None
    run = reloaded

    simulated = profile.data_source == "mock"
    logger.info(
        "health_check.manual_run_saved",
        extra={
            "event": "health_check.manual_run_saved",
            "runId": str(run.id),
            "profileId": str(profile.id),
            "dataSource": profile.data_source,
            "simulated": simulated,
            "overallStatus": outcome.overall_status,
            "durationMs": outcome.duration_ms,
        },
    )
    return HealthCheckRunResponse.from_run(run, database_name=profile.name, simulated=simulated)


async def list_health_checks(
    session: AsyncSession,
    settings: Settings,
    profile_id: uuid.UUID,
    *,
    limit: int = 20,
) -> HealthCheckRunListResponse:
    profile = await _get_visible_profile(session, settings, profile_id)
    runs = await HealthCheckRepository(session).list_runs(database_id=profile.id, limit=limit)
    simulated = profile.data_source == "mock"
    items = [
        HealthCheckRunResponse.from_run(run, database_name=profile.name, simulated=simulated)
        for run in runs
    ]
    return HealthCheckRunListResponse(items=items, total=len(items))


async def get_health_check(
    session: AsyncSession,
    settings: Settings,
    profile_id: uuid.UUID,
    run_id: uuid.UUID,
) -> HealthCheckRunResponse:
    profile = await _get_visible_profile(session, settings, profile_id)
    run = await HealthCheckRepository(session).get_run(run_id, database_id=profile.id)
    if run is None:
        raise _run_not_found()
    simulated = profile.data_source == "mock"
    return HealthCheckRunResponse.from_run(run, database_name=profile.name, simulated=simulated)
