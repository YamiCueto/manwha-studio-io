"""Add worker ownership leases, heartbeat, and fencing generation columns.

Revision ID: 0003_worker_ownership_leases
Revises: 0002_chapter_batch_processing
Create Date: 2026-12-25
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import context, op

revision: str = "0003_worker_ownership_leases"
down_revision: str | Sequence[str] | None = "0002_chapter_batch_processing"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("batch_jobs", sa.Column("lease_owner", sa.String(length=128), nullable=True))
    op.add_column("batch_jobs", sa.Column("lease_expires_at", sa.DateTime(), nullable=True))
    op.add_column("batch_jobs", sa.Column("heartbeat_at", sa.DateTime(), nullable=True))
    op.add_column(
        "batch_jobs",
        sa.Column("owner_generation", sa.Integer(), nullable=False, server_default="0"),
    )
    op.create_check_constraint(
        "ck_batch_jobs_owner_gen_nonneg", "batch_jobs", "owner_generation >= 0"
    )
    op.create_index("ix_batch_jobs_lease_expires", "batch_jobs", ["status", "lease_expires_at"])

    op.add_column(
        "batch_job_items",
        sa.Column("owner_generation", sa.Integer(), nullable=False, server_default="0"),
    )
    op.create_check_constraint(
        "ck_batch_items_owner_gen_nonneg", "batch_job_items", "owner_generation >= 0"
    )


def downgrade() -> None:
    if not context.is_offline_mode():
        from manhwa_ocr.infrastructure.database.migration_guard import (
            assert_destructive_migration_allowed,
        )

        active_db = op.get_bind().execute(sa.text("SELECT DATABASE()")).scalar_one_or_none()
        assert_destructive_migration_allowed(active_db)

    op.drop_constraint("ck_batch_items_owner_gen_nonneg", "batch_job_items", type_="check")
    op.drop_column("batch_job_items", "owner_generation")

    op.drop_index("ix_batch_jobs_lease_expires", table_name="batch_jobs")
    op.drop_constraint("ck_batch_jobs_owner_gen_nonneg", "batch_jobs", type_="check")
    op.drop_column("batch_jobs", "owner_generation")
    op.drop_column("batch_jobs", "heartbeat_at")
    op.drop_column("batch_jobs", "lease_expires_at")
    op.drop_column("batch_jobs", "lease_owner")
