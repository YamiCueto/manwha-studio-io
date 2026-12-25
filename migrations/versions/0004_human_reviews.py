"""Add page_reviews and page_review_revisions tables with optimistic locking.

Revision ID: 0004_human_reviews
Revises: 0003_worker_ownership_leases
Create Date: 2026-12-25
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import context, op
from sqlalchemy.dialects import mysql

revision: str = "0004_human_reviews"
down_revision: str | Sequence[str] | None = "0003_worker_ownership_leases"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TABLE_OPTS = {
    "mysql_engine": "InnoDB",
    "mysql_charset": "utf8mb4",
    "mysql_collate": "utf8mb4_unicode_ci",
}


def upgrade() -> None:
    op.create_table(
        "page_reviews",
        sa.Column("id", mysql.CHAR(length=36), nullable=False),
        sa.Column("project_id", mysql.CHAR(length=36), nullable=False),
        sa.Column("chapter_id", mysql.CHAR(length=36), nullable=False),
        sa.Column("chapter_page_id", mysql.CHAR(length=36), nullable=False),
        sa.Column("processing_run_id", mysql.CHAR(length=36), nullable=True),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("panels_json", mysql.LONGTEXT(), nullable=False),
        sa.Column("regions_json", mysql.LONGTEXT(), nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("updated_by", sa.String(length=128), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.CheckConstraint("version >= 1", name="ck_page_reviews_version_pos"),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["chapter_id"], ["chapters.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["chapter_page_id"], ["chapter_pages.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["processing_run_id"], ["processing_runs.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("chapter_page_id", name="uq_page_reviews_chapter_page"),
        **_TABLE_OPTS,
    )
    op.create_index("ix_page_reviews_chapter_id", "page_reviews", ["chapter_id"])
    op.create_index("ix_page_reviews_run_id", "page_reviews", ["processing_run_id"])

    op.create_table(
        "page_review_revisions",
        sa.Column("id", mysql.CHAR(length=36), nullable=False),
        sa.Column("review_id", mysql.CHAR(length=36), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("processing_run_id", mysql.CHAR(length=36), nullable=True),
        sa.Column("panels_json", mysql.LONGTEXT(), nullable=False),
        sa.Column("regions_json", mysql.LONGTEXT(), nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("updated_by", sa.String(length=128), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.CheckConstraint("version >= 1", name="ck_review_revisions_version_pos"),
        sa.ForeignKeyConstraint(["review_id"], ["page_reviews.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["processing_run_id"], ["processing_runs.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("review_id", "version", name="uq_review_revisions_review_ver"),
        **_TABLE_OPTS,
    )
    op.create_index("ix_review_revisions_review_id", "page_review_revisions", ["review_id"])


def downgrade() -> None:
    if not context.is_offline_mode():
        from manhwa_ocr.infrastructure.database.migration_guard import (
            assert_destructive_migration_allowed,
        )

        active_db = op.get_bind().execute(sa.text("SELECT DATABASE()")).scalar_one_or_none()
        assert_destructive_migration_allowed(active_db)

    op.drop_table("page_review_revisions")
    op.drop_table("page_reviews")
