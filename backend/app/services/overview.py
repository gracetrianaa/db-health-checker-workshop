from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import case, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.db.models import DatabaseProfile, HealthCheckRun
from app.schemas.overview import (
    AttentionItem,
    OverviewResponse,
    OverviewSummary,
    RecentCheckItem,
)

_STATUS_FIELDS = {
    "HEALTHY": "healthy",
    "WARNING": "warning",
    "CRITICAL": "critical",
    "UNKNOWN": "unknown",
    "NOT_APPLICABLE": "not_applicable",
}


async def build_overview(session: AsyncSession, settings: Settings) -> OverviewResponse:
    data_sources = ("mock", "live") if settings.demo_mode else ("live",)
    visible = (DatabaseProfile.archived_at.is_(None), DatabaseProfile.data_source.in_(data_sources))

    totals = (
        await session.execute(
            select(
                func.count(DatabaseProfile.id),
                func.count(DatabaseProfile.id).filter(DatabaseProfile.is_enabled.is_(True)),
            ).where(*visible)
        )
    ).one()
    total_databases, enabled_databases = int(totals[0]), int(totals[1])

    status_rows = (
        await session.execute(
            select(DatabaseProfile.last_status, func.count(DatabaseProfile.id))
            .where(*visible)
            .group_by(DatabaseProfile.last_status)
        )
    ).all()
    status_counts = {field: 0 for field in _STATUS_FIELDS.values()}
    for status, count in status_rows:
        field = _STATUS_FIELDS.get(status)
        if field is not None:
            status_counts[field] = int(count)

    status_priority = case((DatabaseProfile.last_status == "CRITICAL", 0), else_=1)
    attention_rows = (
        await session.execute(
            select(DatabaseProfile)
            .where(*visible, DatabaseProfile.last_status.in_(("WARNING", "CRITICAL")))
            .order_by(status_priority, DatabaseProfile.last_checked_at.desc().nullslast())
            .limit(5)
        )
    ).scalars().all()

    recent_rows = (
        await session.execute(
            select(HealthCheckRun, DatabaseProfile.name)
            .join(DatabaseProfile, HealthCheckRun.database_id == DatabaseProfile.id)
            .where(DatabaseProfile.data_source.in_(data_sources))
            .order_by(HealthCheckRun.created_at.desc())
            .limit(5)
        )
    ).all()

    return OverviewResponse(
        mock_mode=settings.demo_mode,
        data_source="mock" if settings.demo_mode else "live",
        generated_at=datetime.now(timezone.utc),
        summary=OverviewSummary(
            total_databases=total_databases,
            enabled_databases=enabled_databases,
            paused_databases=total_databases - enabled_databases,
            **status_counts,
        ),
        attention=[
            AttentionItem(
                id=row.id,
                name=row.name,
                environment=row.environment,
                scenario_key=row.scenario_key,
                last_status=row.last_status,
                last_checked_at=row.last_checked_at,
            )
            for row in attention_rows
        ],
        recent_checks=[
            RecentCheckItem(
                id=run.id,
                database_id=run.database_id,
                database_name=name,
                trigger_type=run.trigger_type,
                execution_status=run.execution_status,
                overall_status=run.overall_status,
                started_at=run.started_at,
                finished_at=run.finished_at,
                duration_ms=run.duration_ms,
                scenario_key=run.scenario_key,
            )
            for run, name in recent_rows
        ],
    )
