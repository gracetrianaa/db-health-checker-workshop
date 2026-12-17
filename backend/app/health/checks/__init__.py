from __future__ import annotations

from app.health.checks.activity import DatabaseActivityCheck
from app.health.checks.base import BaseHealthCheck, CheckContext
from app.health.checks.connections import ConnectionUtilizationCheck
from app.health.checks.connectivity import ConnectivityCheck
from app.health.checks.locks import BlockingSessionCheck
from app.health.checks.queries import LongRunningQueryCheck
from app.health.checks.replication import ReplicationHealthCheck
from app.health.checks.storage import DatabaseSizeCheck

# Ordered registry of every supported health check.
ALL_CHECKS: tuple[BaseHealthCheck, ...] = (
    ConnectivityCheck(),
    ConnectionUtilizationCheck(),
    DatabaseSizeCheck(),
    LongRunningQueryCheck(),
    BlockingSessionCheck(),
    ReplicationHealthCheck(),
    DatabaseActivityCheck(),
)

__all__ = [
    "ALL_CHECKS",
    "BaseHealthCheck",
    "BlockingSessionCheck",
    "CheckContext",
    "ConnectionUtilizationCheck",
    "ConnectivityCheck",
    "DatabaseActivityCheck",
    "DatabaseSizeCheck",
    "LongRunningQueryCheck",
    "ReplicationHealthCheck",
]
