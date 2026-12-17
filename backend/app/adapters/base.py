from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ConnectionTestOutcome:
    """Normalized result of a single connection test, shared by mock and live adapters."""

    success: bool
    latency_ms: int
    server_version: str | None = None
    error_code: str | None = None
    error_message: str | None = None
