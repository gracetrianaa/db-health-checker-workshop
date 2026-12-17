from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass

from app.core.config import Settings
from app.db.models import DatabaseProfile
from app.health.errors import recommendation_for_error
from app.health.models import (
    NON_FAILURE_CONNECTION_CODES,
    CheckEvaluation,
    HealthStatus,
)
from app.health.protocols import QuerySession


@dataclass(frozen=True)
class CheckContext:
    session: QuerySession
    profile: DatabaseProfile
    settings: Settings


class BaseHealthCheck(ABC):
    """A single read-only diagnostic check with self-describing metadata."""

    key: str
    name: str
    category: str
    order: int
    description: str
    recommendation: str
    expected_threshold: str

    @abstractmethod
    async def evaluate(self, ctx: CheckContext) -> CheckEvaluation:
        """Run the check and return its evaluation; errors are isolated by the engine."""

    def permission_denied_evaluation(self, *, requirement: str) -> CheckEvaluation:
        return CheckEvaluation(
            status="UNKNOWN",
            actual_value="Insufficient privileges",
            error_code="insufficient_privileges",
            error_details=requirement,
            recommendation=recommendation_for_error("insufficient_privileges", fallback=self.recommendation),
        )

    def error_evaluation(self, error_code: str, error_details: str) -> CheckEvaluation:
        return CheckEvaluation(
            status="UNKNOWN",
            actual_value="Not available",
            error_code=error_code,
            error_details=error_details,
            recommendation=recommendation_for_error(error_code, fallback=self.recommendation),
        )

    def query_failed_evaluation(self, explanation: str) -> CheckEvaluation:
        return self.error_evaluation("query_failed", explanation)

    def not_evaluated_evaluation(self, error_code: str, error_details: str) -> CheckEvaluation:
        return CheckEvaluation(
            status="UNKNOWN",
            actual_value="Not evaluated",
            error_code="not_evaluated",
            error_details=error_details,
            recommendation=recommendation_for_error("not_evaluated", fallback=self.recommendation),
        )

    def connection_error_evaluation(self, error_code: str, error_details: str) -> CheckEvaluation:
        status: HealthStatus = "UNKNOWN" if error_code in NON_FAILURE_CONNECTION_CODES else "CRITICAL"
        return CheckEvaluation(
            status=status,
            actual_value="Unavailable",
            error_code=error_code,
            error_details=error_details,
            recommendation=self.recommendation,
        )
