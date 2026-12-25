"""Add chapter_pages, batch_jobs, and batch_job_items tables.

Revision ID: 0002_chapter_batch_processing
Revises: 0001_initial_schema
Create Date: 2026-12-25
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import context, op
from sqlalchemy.dialects import mysql

revision: str = "0002_chapter_batch_processing"
down_revision: str | Sequence[str] | None = "0001_initial_schema"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TABLE_OPTS = {
    "mysql_engine": "InnoDB",
    "mysql_charset": "utf8mb4",
    "mysql_collate": "utf8mb4_unicode_ci",
}


def upgrade() -> None:
    op.create_table(
        "chapter_pages",
        sa.Column("id", mysql.CHAR(length=36), nullable=False),
        sa.Column("chapter_id", mysql.CHAR(length=36), nullable=False),
        sa.Column("source_image_id", mysql.CHAR(length=36), nullable=False),
        sa.Column("page_number", sa.Integer(), nullable=False),
        sa.Column("original_filename", sa.String(length=255), nullable=False),
        sa.Column("source_kind", sa.String(length=32), nullable=False),
        sa.Column("is_duplicate", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.CheckConstraint("page_number >= 1", name="ck_chapter_pages_num_pos"),
        sa.CheckConstraint(
            "source_kind IN ('directory', 'zip', 'files')", name="ck_chapter_pages_source_kind"
        ),
        sa.ForeignKeyConstraint(["chapter_id"], ["chapters.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["source_image_id"], ["source_images.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("chapter_id", "page_number", name="uq_chapter_pages_chapter_num"),
        **_TABLE_OPTS,
    )
    op.create_index("ix_chapter_pages_chapter_id", "chapter_pages", ["chapter_id"])
    op.create_index("ix_chapter_pages_source_image_id", "chapter_pages", ["source_image_id"])

    op.create_table(
        "batch_jobs",
        sa.Column("id", mysql.CHAR(length=36), nullable=False),
        sa.Column("project_id", mysql.CHAR(length=36), nullable=False),
        sa.Column("chapter_id", mysql.CHAR(length=36), nullable=False),
        sa.Column("mode", sa.String(length=32), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("config_json", mysql.LONGTEXT(), nullable=False),
        sa.Column("total_pages", sa.Integer(), nullable=False),
        sa.Column("processed_pages", sa.Integer(), nullable=False),
        sa.Column("succeeded_pages", sa.Integer(), nullable=False),
        sa.Column("failed_pages", sa.Integer(), nullable=False),
        sa.Column("cancel_requested", sa.Boolean(), nullable=False),
        sa.Column("worker_id", sa.String(length=128), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("started_at", sa.DateTime(), nullable=True),
        sa.Column("completed_at", sa.DateTime(), nullable=True),
        sa.Column("duration_ms", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.CheckConstraint(
            "mode IN ('ocr_only', 'segment_only', 'segment_ocr', 'segment_dialogue_ocr')",
            name="ck_batch_jobs_mode",
        ),
        sa.CheckConstraint(
            "status IN ('pending', 'running', 'completed', 'partial', 'failed', "
            "'cancelled', 'interrupted')",
            name="ck_batch_jobs_status",
        ),
        sa.CheckConstraint("total_pages >= 0", name="ck_batch_jobs_total_nonneg"),
        sa.CheckConstraint("processed_pages >= 0", name="ck_batch_jobs_proc_nonneg"),
        sa.CheckConstraint("succeeded_pages >= 0", name="ck_batch_jobs_ok_nonneg"),
        sa.CheckConstraint("failed_pages >= 0", name="ck_batch_jobs_fail_nonneg"),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["chapter_id"], ["chapters.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        **_TABLE_OPTS,
    )
    op.create_index("ix_batch_jobs_chapter_id", "batch_jobs", ["chapter_id"])
    op.create_index("ix_batch_jobs_status", "batch_jobs", ["status"])
    op.create_index("ix_batch_jobs_created_at", "batch_jobs", ["created_at"])

    op.create_table(
        "batch_job_items",
        sa.Column("id", mysql.CHAR(length=36), nullable=False),
        sa.Column("job_id", mysql.CHAR(length=36), nullable=False),
        sa.Column("chapter_page_id", mysql.CHAR(length=36), nullable=False),
        sa.Column("source_image_id", mysql.CHAR(length=36), nullable=False),
        sa.Column("page_number", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("processing_run_id", mysql.CHAR(length=36), nullable=True),
        sa.Column("worker_id", sa.String(length=128), nullable=True),
        sa.Column("started_at", sa.DateTime(), nullable=True),
        sa.Column("completed_at", sa.DateTime(), nullable=True),
        sa.Column("duration_ms", sa.Integer(), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.CheckConstraint("page_number >= 1", name="ck_batch_items_page_pos"),
        sa.CheckConstraint("attempts >= 0", name="ck_batch_items_attempts_nonneg"),
        sa.CheckConstraint(
            "status IN ('pending', 'running', 'completed', 'failed', 'cancelled', 'interrupted')",
            name="ck_batch_items_status",
        ),
        sa.ForeignKeyConstraint(["job_id"], ["batch_jobs.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["chapter_page_id"], ["chapter_pages.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["source_image_id"], ["source_images.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["processing_run_id"], ["processing_runs.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("job_id", "chapter_page_id", name="uq_batch_items_job_page"),
        **_TABLE_OPTS,
    )
    op.create_index(
        "ix_batch_items_job_status_page", "batch_job_items", ["job_id", "status", "page_number"]
    )
    op.create_index("ix_batch_items_run_id", "batch_job_items", ["processing_run_id"])


def downgrade() -> None:
    if not context.is_offline_mode():
        from manhwa_ocr.infrastructure.database.migration_guard import (
            assert_destructive_migration_allowed,
        )

        active_db = op.get_bind().execute(sa.text("SELECT DATABASE()")).scalar_one_or_none()
        assert_destructive_migration_allowed(active_db)

    op.drop_table("batch_job_items")
    op.drop_table("batch_jobs")
    op.drop_table("chapter_pages")
