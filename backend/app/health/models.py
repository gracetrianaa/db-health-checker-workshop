from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Literal

HealthStatus = Literal["HEALTHY", "WARNING", "CRITICAL", "UNKNOWN", "NOT_APPLICABLE"]

STATUS_SEVERITY: dict[str, int] = {
    "NOT_APPLICABLE": 0,
    "HEALTHY": 1,
    "UNKNOWN": 2,
    "WARNING": 3,
    "CRITICAL": 4,
}

STATUS_SUMMARY_KEYS: dict[str, str] = {
    "HEALTHY": "healthy",
    "WARNING": "warning",
    "CRITICAL": "critical",
    "UNKNOWN": "unknown",
    "NOT_APPLICABLE": "notApplicable",
}

# Error codes produced without a working database connection that describe a
# monitoring configuration problem rather than an unavailable database.
NON_FAILURE_CONNECTION_CODES = frozenset(
    {
        "insufficient_privileges",
        "credential_unavailable",
        "credential_decryption_failed",
        "secret_unavailable",
    }
)


@dataclass(frozen=True)
class CheckEvaluation:
    """Check-specific outcome before the engine attaches shared metadata."""

    status: HealthStatus
    actual_value: str
    value_numeric: float | None = None
    unit: str | None = None
    threshold_warning: float | None = None
    threshold_critical: float | None = None
    expected_threshold: str | None = None
    description: str | None = None
    recommendation: str | None = None
    error_code: str | None = None
    error_details: str | None = None
    details: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class CheckResultData:
    """Normalized result for a single health check, shared by live and mock runs."""

    key: str
    name: str
    category: str
    status: HealthStatus
    actual_value: str
    expected_threshold: str
    description: str
    recommendation: str
    executed_at: datetime
    duration_ms: int
    value_numeric: float | None = None
    unit: str | None = None
    threshold_warning: float | None = None
    threshold_critical: float | None = None
    error_code: str | None = None
    error_details: str | None = None
    details: dict[str, Any] = field(default_factory=dict)
    display_order: int = 0


@dataclass(frozen=True)
class HealthRunOutcome:
    """Complete outcome of one manual health-check run before persistence."""

    results: list[CheckResultData]
    overall_status: HealthStatus
    summary: dict[str, Any]
    started_at: datetime
    finished_at: datetime
    duration_ms: int
    execution_status: str = "SUCCEEDED"


def compute_overall_status(results: list[CheckResultData]) -> HealthStatus:
    if not results:
        return "UNKNOWN"
    return max(results, key=lambda result: STATUS_SEVERITY[result.status]).status


def summarize_results(results: list[CheckResultData]) -> dict[str, Any]:
    summary: dict[str, Any] = {field_name: 0 for field_name in STATUS_SUMMARY_KEYS.values()}
    summary["total"] = len(results)
    for result in results:
        summary[STATUS_SUMMARY_KEYS[result.status]] += 1
    summary["checksNeedingAttention"] = summary["warning"] + summary["critical"]
    return summary
