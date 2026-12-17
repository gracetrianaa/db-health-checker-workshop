"""health check engine result metadata

Revision ID: b7f3c9d1e2a4
Revises: 9b7e4f2a1c3d
Create Date: 2026-12-17 13:30:00.000000
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "b7f3c9d1e2a4"
down_revision: str | Sequence[str] | None = "9b7e4f2a1c3d"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("health_check_results", sa.Column("description", sa.Text(), nullable=True))
    op.add_column("health_check_results", sa.Column("recommendation", sa.Text(), nullable=True))
    op.add_column("health_check_results", sa.Column("expected_threshold", sa.Text(), nullable=True))
    op.add_column("health_check_results", sa.Column("executed_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("health_check_results", sa.Column("duration_ms", sa.Integer(), nullable=True))
    op.alter_column(
        "health_check_results",
        "reason_message",
        existing_type=sa.String(length=500),
        type_=sa.Text(),
        existing_nullable=True,
    )


def downgrade() -> None:
    op.alter_column(
        "health_check_results",
        "reason_message",
        existing_type=sa.Text(),
        type_=sa.String(length=500),
        existing_nullable=True,
    )
    op.drop_column("health_check_results", "duration_ms")
    op.drop_column("health_check_results", "executed_at")
    op.drop_column("health_check_results", "expected_threshold")
    op.drop_column("health_check_results", "recommendation")
    op.drop_column("health_check_results", "description")
