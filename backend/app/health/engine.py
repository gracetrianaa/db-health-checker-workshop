from __future__ import annotations

import logging
import time
from datetime import datetime, timezone
from typing import Sequence

from app.adapters.mock import MockHealthAdapter
from app.adapters.postgresql import PostgresHealthAdapter
from app.core.config import Settings
from app.db.models import DatabaseProfile
from app.health.checks import ALL_CHECKS
from app.health.checks.base import BaseHealthCheck, CheckContext
from app.health.errors import classify_health_query_error, shorten
from app.health.models import (
    CheckEvaluation,
    CheckResultData,
    HealthRunOutcome,
    compute_overall_status,
    summarize_results,
)
from app.health.protocols import HealthDataAdapter, QuerySession

logger = logging.getLogger("app.health.engine")

_ERROR_DETAILS_LIMIT = 1000


class HealthCheckEngine:
    """Runs every registered read-only check against one database profile.

    Connection failures and per-check failures are isolated: a failing check is
    recorded as UNKNOWN (or CRITICAL for an unreachable live database) without
    aborting the remaining checks.
    """

    def __init__(
        self,
        settings: Settings,
        checks: Sequence[BaseHealthCheck] | None = None,
    ) -> None:
        self._settings = settings
        self._checks = tuple(checks) if checks is not None else ALL_CHECKS

    async def run(
        self,
        profile: DatabaseProfile,
        *,
        password: str | None = None,
        preflight_error: tuple[str, str] | None = None,
    ) -> HealthRunOutcome:
        started_at = datetime.now(timezone.utc)
        run_started = time.perf_counter()
        adapter = self._build_adapter(profile, password=password)
        simulated = adapter.simulated

        session: QuerySession | None = None
        connect_error = preflight_error
        if connect_error is None:
            try:
                session = await adapter.connect()
            except Exception as exc:  # noqa: BLE001 - every connection failure is classified
                connect_error = adapter.classify_connect_error(exc)
        connect_duration_ms = max(1, round((time.perf_counter() - run_started) * 1000))

        results: list[CheckResultData] = []
        try:
            if connect_error is not None or session is None:
                code, message = connect_error or ("connection_failed", "The database connection could not be established.")
                executed_at = datetime.now(timezone.utc)
                for index, check in enumerate(self._checks, start=1):
                    if check.key == "connectivity":
                        evaluation = check.connection_error_evaluation(code, message)
                        duration_ms = connect_duration_ms
                    else:
                        evaluation = check.not_evaluated_evaluation(
                            code,
                            f"Not evaluated because the connectivity check failed ({code}): {message}",
                        )
                        duration_ms = 0
                    results.append(
                        self._build_result(
                            check,
                            evaluation,
                            executed_at=executed_at,
                            duration_ms=duration_ms,
                            index=index,
                            simulated=simulated,
                        )
                    )
            else:
                context = CheckContext(session=session, profile=profile, settings=self._settings)
                for index, check in enumerate(self._checks, start=1):
                    executed_at = datetime.now(timezone.utc)
                    check_started = time.perf_counter()
                    try:
                        evaluation = await check.evaluate(context)
                    except Exception as exc:  # noqa: BLE001 - isolate each check's failure
                        error_code, error_details = classify_health_query_error(
                            exc,
                            statement_timeout_ms=self._settings.health_check_statement_timeout_ms,
                        )
                        evaluation = check.error_evaluation(error_code, error_details)
                        logger.warning(
                            "health_check.check_failed",
                            extra={
                                "event": "health_check.check_failed",
                                "checkKey": check.key,
                                "profileId": str(profile.id),
                                "dataSource": profile.data_source,
                                "errorCode": error_code,
                            },
                        )
                    duration_ms = max(1, round((time.perf_counter() - check_started) * 1000))
                    results.append(
                        self._build_result(
                            check,
                            evaluation,
                            executed_at=executed_at,
                            duration_ms=duration_ms,
                            index=index,
                            simulated=simulated,
                        )
                    )
        finally:
            if session is not None:
                try:
                    await session.close()
                except Exception:  # noqa: BLE001 - best-effort cleanup of the monitoring session
                    logger.debug(
                        "health_check.session_close_failed",
                        extra={"event": "health_check.session_close_failed", "profileId": str(profile.id)},
                    )

        finished_at = datetime.now(timezone.utc)
        duration_ms = max(1, round((time.perf_counter() - run_started) * 1000))
        overall_status = compute_overall_status(results)
        summary = summarize_results(results)
        counts = {key: summary[key] for key in ("healthy", "warning", "critical", "unknown", "notApplicable")}
        logger.info(
            "health_check.completed",
            extra={
                "event": "health_check.completed",
                "profileId": str(profile.id),
                "dataSource": profile.data_source,
                "simulated": simulated,
                "overallStatus": overall_status,
                "durationMs": duration_ms,
                "checks": counts,
            },
        )
        return HealthRunOutcome(
            results=results,
            overall_status=overall_status,
            summary=summary,
            started_at=started_at,
            finished_at=finished_at,
            duration_ms=duration_ms,
        )

    def _build_adapter(self, profile: DatabaseProfile, *, password: str | None) -> HealthDataAdapter:
        if profile.data_source == "mock":
            return MockHealthAdapter(profile)
        return PostgresHealthAdapter(
            profile,
            password=password,
            connect_timeout_seconds=self._settings.connection_timeout_seconds,
            statement_timeout_ms=self._settings.health_check_statement_timeout_ms,
        )

    @staticmethod
    def _build_result(
        check: BaseHealthCheck,
        evaluation: CheckEvaluation,
        *,
        executed_at: datetime,
        duration_ms: int,
        index: int,
        simulated: bool,
    ) -> CheckResultData:
        details = dict(evaluation.details)
        if simulated:
            details["simulated"] = True
        return CheckResultData(
            key=check.key,
            name=check.name,
            category=check.category,
            status=evaluation.status,
            actual_value=evaluation.actual_value,
            expected_threshold=evaluation.expected_threshold or check.expected_threshold,
            description=evaluation.description or check.description,
            recommendation=evaluation.recommendation or check.recommendation,
            executed_at=executed_at,
            duration_ms=duration_ms,
            value_numeric=evaluation.value_numeric,
            unit=evaluation.unit,
            threshold_warning=evaluation.threshold_warning,
            threshold_critical=evaluation.threshold_critical,
            error_code=evaluation.error_code,
            error_details=shorten(evaluation.error_details, _ERROR_DETAILS_LIMIT)
            if evaluation.error_details
            else None,
            details=details,
            display_order=check.order if check.order else index * 10,
        )
