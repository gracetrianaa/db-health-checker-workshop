"""database profiles inventory

Revision ID: 9b7e4f2a1c3d
Revises: 430639cee931
Create Date: 2026-12-17 12:00:00.000000
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = '9b7e4f2a1c3d'
down_revision: str | Sequence[str] | None = '430639cee931'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.rename_table('monitored_databases', 'database_profiles')

    for constraint in (
        'ck_monitored_databases_engine',
        'ck_monitored_databases_data_source',
        'ck_monitored_databases_port',
        'ck_monitored_databases_check_interval',
        'ck_monitored_databases_last_status',
    ):
        op.execute(f'ALTER TABLE database_profiles RENAME CONSTRAINT {constraint} TO {constraint.replace("ck_monitored_databases_", "ck_database_profiles_")}')

    for index in (
        'uq_monitored_databases_active_name',
        'uq_monitored_databases_active_target',
        'ix_monitored_databases_due',
        'ix_monitored_databases_archive_status',
    ):
        op.execute(f'ALTER INDEX {index} RENAME TO {index.replace("monitored_databases", "database_profiles")}')

    # Monitorable environments are now Production / UAT / Development.
    op.execute("UPDATE database_profiles SET environment = 'uat' WHERE environment = 'staging'")
    op.execute('ALTER TABLE database_profiles RENAME CONSTRAINT ck_monitored_databases_environment TO ck_database_profiles_environment')
    op.drop_constraint('ck_database_profiles_environment', 'database_profiles', type_='check')
    op.create_check_constraint(
        'ck_database_profiles_environment',
        'database_profiles',
        "environment IN ('production', 'uat', 'development')",
    )

    op.alter_column(
        'database_profiles', 'scenario_key', existing_type=sa.String(length=64), nullable=True, server_default=None
    )

    op.add_column('database_profiles', sa.Column('username', sa.String(length=128), nullable=True))
    op.execute("UPDATE database_profiles SET username = 'sentinel_ro' WHERE username IS NULL")
    op.alter_column('database_profiles', 'username', existing_type=sa.String(length=128), nullable=False)

    op.add_column('database_profiles', sa.Column('password_ciphertext', sa.Text(), nullable=True))
    op.add_column('database_profiles', sa.Column('secret_reference', sa.String(length=255), nullable=True))
    op.add_column(
        'database_profiles',
        sa.Column('tls_mode', sa.String(length=16), server_default=sa.text("'prefer'"), nullable=False),
    )
    op.add_column(
        'database_profiles',
        sa.Column('connection_status', sa.String(length=20), server_default=sa.text("'UNKNOWN'"), nullable=False),
    )
    op.add_column('database_profiles', sa.Column('last_connection_checked_at', sa.DateTime(timezone=True), nullable=True))
    op.add_column('database_profiles', sa.Column('last_connection_latency_ms', sa.Integer(), nullable=True))
    op.add_column('database_profiles', sa.Column('last_server_version', sa.String(length=255), nullable=True))
    op.add_column('database_profiles', sa.Column('last_connection_error_code', sa.String(length=64), nullable=True))
    op.add_column(
        'database_profiles', sa.Column('last_connection_error_message', sa.String(length=500), nullable=True)
    )

    op.create_check_constraint(
        'ck_database_profiles_tls_mode',
        'database_profiles',
        "tls_mode IN ('disable', 'prefer', 'require', 'verify-full')",
    )
    op.create_check_constraint(
        'ck_database_profiles_connection_status',
        'database_profiles',
        "connection_status IN ('UNKNOWN', 'CONNECTED', 'FAILED')",
    )
    op.create_check_constraint(
        'ck_database_profiles_credential_exclusive',
        'database_profiles',
        'password_ciphertext IS NULL OR secret_reference IS NULL',
    )
    op.create_check_constraint(
        'ck_database_profiles_live_credential',
        'database_profiles',
        "data_source = 'mock' OR password_ciphertext IS NOT NULL OR secret_reference IS NOT NULL",
    )


def downgrade() -> None:
    op.drop_constraint('ck_database_profiles_live_credential', 'database_profiles', type_='check')
    op.drop_constraint('ck_database_profiles_credential_exclusive', 'database_profiles', type_='check')
    op.drop_constraint('ck_database_profiles_connection_status', 'database_profiles', type_='check')
    op.drop_constraint('ck_database_profiles_tls_mode', 'database_profiles', type_='check')

    for column in (
        'last_connection_error_message',
        'last_connection_error_code',
        'last_server_version',
        'last_connection_latency_ms',
        'last_connection_checked_at',
        'connection_status',
        'tls_mode',
        'secret_reference',
        'password_ciphertext',
        'username',
    ):
        op.drop_column('database_profiles', column)

    op.execute("UPDATE database_profiles SET scenario_key = 'healthy' WHERE scenario_key IS NULL")
    op.alter_column(
        'database_profiles',
        'scenario_key',
        existing_type=sa.String(length=64),
        nullable=False,
        server_default=sa.text("'healthy'"),
    )

    op.drop_constraint('ck_database_profiles_environment', 'database_profiles', type_='check')
    op.create_check_constraint(
        'ck_database_profiles_environment',
        'database_profiles',
        "environment IN ('production', 'staging', 'uat', 'development')",
    )
    op.execute('ALTER TABLE database_profiles RENAME CONSTRAINT ck_database_profiles_environment TO ck_monitored_databases_environment')

    for index in (
        'uq_database_profiles_active_name',
        'uq_database_profiles_active_target',
        'ix_database_profiles_due',
        'ix_database_profiles_archive_status',
    ):
        op.execute(f'ALTER INDEX {index} RENAME TO {index.replace("database_profiles", "monitored_databases")}')

    for constraint in (
        'ck_monitored_databases_engine',
        'ck_monitored_databases_data_source',
        'ck_monitored_databases_port',
        'ck_monitored_databases_check_interval',
        'ck_monitored_databases_last_status',
    ):
        op.execute(f'ALTER TABLE database_profiles RENAME CONSTRAINT {constraint.replace("ck_monitored_databases_", "ck_database_profiles_")} TO {constraint}')

    op.rename_table('database_profiles', 'monitored_databases')
