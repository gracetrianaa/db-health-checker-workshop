from __future__ import annotations

from app.adapters.base import ConnectionTestOutcome
from app.db.models import DatabaseProfile

# Deterministic simulated connection-test outcomes per demo scenario.
# No socket is ever opened by this adapter.
_SCENARIO_OUTCOMES: dict[str, ConnectionTestOutcome] = {
    "healthy": ConnectionTestOutcome(
        success=True,
        latency_ms=18,
        server_version="PostgreSQL 16.4 (simulated)",
    ),
    "high_connection_utilization": ConnectionTestOutcome(
        success=True,
        latency_ms=26,
        server_version="PostgreSQL 15.6 (simulated)",
    ),
    "long_running_queries": ConnectionTestOutcome(
        success=True,
        latency_ms=22,
        server_version="PostgreSQL 16.2 (simulated)",
    ),
    "blocking_sessions": ConnectionTestOutcome(
        success=True,
        latency_ms=24,
        server_version="PostgreSQL 16.3 (simulated)",
    ),
    "high_database_size": ConnectionTestOutcome(
        success=True,
        latency_ms=31,
        server_version="PostgreSQL 15.8 (simulated)",
    ),
    "replication_lag": ConnectionTestOutcome(
        success=True,
        latency_ms=19,
        server_version="PostgreSQL 16.4 (simulated)",
    ),
    "inactive_replication_slots": ConnectionTestOutcome(
        success=True,
        latency_ms=21,
        server_version="PostgreSQL 16.1 (simulated)",
    ),
    "unreachable": ConnectionTestOutcome(
        success=False,
        latency_ms=5001,
        error_code="connection_timeout",
        error_message="Simulated: no response from the mock host within the 5 s connection timeout.",
    ),
    "insufficient_privileges": ConnectionTestOutcome(
        success=False,
        latency_ms=14,
        error_code="insufficient_privileges",
        error_message=(
            "Simulated: the mock server accepted the credentials, but the role lacks permission "
            "for the monitoring metadata query."
        ),
    ),
}


class MockConnectionTester:
    """Simulated connection test for fictional demo profiles (data_source = 'mock')."""

    def test(self, profile: DatabaseProfile) -> ConnectionTestOutcome:
        return _SCENARIO_OUTCOMES.get(profile.scenario_key or "healthy", _SCENARIO_OUTCOMES["healthy"])
