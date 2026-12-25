"""Initial relational schema for Manhwa Studio IO.

Revision ID: 0001_initial_schema
Revises:
Create Date: 2026-12-25
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import mysql

revision: str = "0001_initial_schema"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TABLE_OPTS = {
    "mysql_engine": "InnoDB",
    "mysql_charset": "utf8mb4",
    "mysql_collate": "utf8mb4_unicode_ci",
}


def upgrade() -> None:
    op.create_table(
        "projects",
        sa.Column("id", mysql.CHAR(length=36), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("slug", sa.String(length=120), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("slug", name="uq_projects_slug"),
        **_TABLE_OPTS,
    )

    op.create_table(
        "chapters",
        sa.Column("id", mysql.CHAR(length=36), nullable=False),
        sa.Column("project_id", mysql.CHAR(length=36), nullable=False),
        sa.Column("chapter_number", sa.String(length=64), nullable=False),
        sa.Column("title", sa.String(length=255), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("project_id", "chapter_number", name="uq_chapters_project_number"),
        **_TABLE_OPTS,
    )
    op.create_index("ix_chapters_project_id", "chapters", ["project_id"])

    op.create_table(
        "source_images",
        sa.Column("id", mysql.CHAR(length=36), nullable=False),
        sa.Column("chapter_id", mysql.CHAR(length=36), nullable=False),
        sa.Column("filename", sa.String(length=255), nullable=False),
        sa.Column("relative_path", sa.String(length=1024), nullable=True),
        sa.Column("sha256", sa.String(length=64), nullable=False),
        sa.Column("image_format", sa.String(length=16), nullable=False),
        sa.Column("width", sa.Integer(), nullable=False),
        sa.Column("height", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.CheckConstraint("width > 0", name="ck_source_images_width_pos"),
        sa.CheckConstraint("height > 0", name="ck_source_images_height_pos"),
        sa.ForeignKeyConstraint(["chapter_id"], ["chapters.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("chapter_id", "sha256", name="uq_source_images_chapter_sha256"),
        **_TABLE_OPTS,
    )
    op.create_index("ix_source_images_chapter_id", "source_images", ["chapter_id"])
    op.create_index("ix_source_images_sha256", "source_images", ["sha256"])

    op.create_table(
        "processing_runs",
        sa.Column("id", mysql.CHAR(length=36), nullable=False),
        sa.Column("source_image_id", mysql.CHAR(length=36), nullable=False),
        sa.Column("run_kind", sa.String(length=32), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("schema_version", sa.String(length=32), nullable=False),
        sa.Column("engine_name", sa.String(length=64), nullable=True),
        sa.Column("engine_model", sa.String(length=128), nullable=True),
        sa.Column("engine_device", sa.String(length=32), nullable=True),
        sa.Column("engine_language", sa.String(length=32), nullable=True),
        sa.Column("config_json", mysql.LONGTEXT(), nullable=False),
        sa.Column("warnings_json", mysql.LONGTEXT(), nullable=False),
        sa.Column("metrics_json", mysql.LONGTEXT(), nullable=False),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("started_at", sa.DateTime(), nullable=True),
        sa.Column("completed_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.CheckConstraint("run_kind IN ('ocr', 'segmentation')", name="ck_runs_kind"),
        sa.CheckConstraint(
            "status IN ('pending', 'running', 'completed', 'failed')", name="ck_runs_status"
        ),
        sa.ForeignKeyConstraint(["source_image_id"], ["source_images.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        **_TABLE_OPTS,
    )
    op.create_index("ix_processing_runs_source_image_id", "processing_runs", ["source_image_id"])
    op.create_index("ix_processing_runs_status", "processing_runs", ["status"])
    op.create_index("ix_processing_runs_created_at", "processing_runs", ["created_at"])

    op.create_table(
        "panels",
        sa.Column("id", mysql.CHAR(length=36), nullable=False),
        sa.Column("run_id", mysql.CHAR(length=36), nullable=False),
        sa.Column("local_id", sa.String(length=64), nullable=False),
        sa.Column("reading_order", sa.Integer(), nullable=False),
        sa.Column("x1", sa.Integer(), nullable=False),
        sa.Column("y1", sa.Integer(), nullable=False),
        sa.Column("x2", sa.Integer(), nullable=False),
        sa.Column("y2", sa.Integer(), nullable=False),
        sa.Column("confidence", sa.Float(), nullable=False),
        sa.Column("detection_method", sa.String(length=128), nullable=False),
        sa.Column("has_clear_border", sa.Boolean(), nullable=False),
        sa.Column("requires_review", sa.Boolean(), nullable=False),
        sa.Column("crop_relative_path", sa.String(length=1024), nullable=True),
        sa.CheckConstraint("x2 > x1 AND y2 > y1", name="ck_panels_bbox_valid"),
        sa.CheckConstraint("confidence >= 0.0 AND confidence <= 1.0", name="ck_panels_conf"),
        sa.CheckConstraint("reading_order >= 1", name="ck_panels_order"),
        sa.ForeignKeyConstraint(["run_id"], ["processing_runs.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("run_id", "id", name="uq_panels_run_id_id"),
        sa.UniqueConstraint("run_id", "local_id", name="uq_panels_run_local_id"),
        **_TABLE_OPTS,
    )
    op.create_index("ix_panels_run_order", "panels", ["run_id", "reading_order"])

    op.create_table(
        "text_regions",
        sa.Column("id", mysql.CHAR(length=36), nullable=False),
        sa.Column("run_id", mysql.CHAR(length=36), nullable=False),
        sa.Column("local_id", sa.String(length=64), nullable=False),
        sa.Column("reading_order", sa.Integer(), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("confidence", sa.Float(), nullable=False),
        sa.Column("polygon_json", mysql.LONGTEXT(), nullable=False),
        sa.Column("region_type", sa.String(length=64), nullable=False),
        sa.Column("speaker_id", sa.String(length=128), nullable=True),
        sa.Column("requires_review", sa.Boolean(), nullable=False),
        sa.CheckConstraint("confidence >= 0.0 AND confidence <= 1.0", name="ck_text_regions_conf"),
        sa.CheckConstraint("reading_order >= 1", name="ck_text_regions_order"),
        sa.ForeignKeyConstraint(["run_id"], ["processing_runs.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("run_id", "id", name="uq_text_regions_run_id_id"),
        sa.UniqueConstraint("run_id", "local_id", name="uq_text_regions_run_local_id"),
        **_TABLE_OPTS,
    )
    op.create_index("ix_text_regions_run_order", "text_regions", ["run_id", "reading_order"])

    op.create_table(
        "dialogue_candidates",
        sa.Column("id", mysql.CHAR(length=36), nullable=False),
        sa.Column("run_id", mysql.CHAR(length=36), nullable=False),
        sa.Column("panel_id", mysql.CHAR(length=36), nullable=True),
        sa.Column("local_id", sa.String(length=64), nullable=False),
        sa.Column("kind", sa.String(length=64), nullable=False),
        sa.Column("x1", sa.Integer(), nullable=False),
        sa.Column("y1", sa.Integer(), nullable=False),
        sa.Column("x2", sa.Integer(), nullable=False),
        sa.Column("y2", sa.Integer(), nullable=False),
        sa.Column("local_x1", sa.Integer(), nullable=True),
        sa.Column("local_y1", sa.Integer(), nullable=True),
        sa.Column("local_x2", sa.Integer(), nullable=True),
        sa.Column("local_y2", sa.Integer(), nullable=True),
        sa.Column("confidence", sa.Float(), nullable=False),
        sa.Column("detection_method", sa.String(length=128), nullable=False),
        sa.Column("requires_review", sa.Boolean(), nullable=False),
        sa.CheckConstraint("x2 > x1 AND y2 > y1", name="ck_dialogue_bbox_valid"),
        sa.CheckConstraint("confidence >= 0.0 AND confidence <= 1.0", name="ck_dialogue_conf"),
        sa.ForeignKeyConstraint(["run_id"], ["processing_runs.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["run_id", "panel_id"],
            ["panels.run_id", "panels.id"],
            name="fk_dialogue_same_run_panel",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("run_id", "id", name="uq_dialogue_run_id_id"),
        sa.UniqueConstraint("run_id", "local_id", name="uq_dialogue_run_local_id"),
        **_TABLE_OPTS,
    )
    op.create_index("ix_dialogue_candidates_run_id", "dialogue_candidates", ["run_id"])

    op.create_table(
        "text_associations",
        sa.Column("id", mysql.CHAR(length=36), nullable=False),
        sa.Column("run_id", mysql.CHAR(length=36), nullable=False),
        sa.Column("text_region_id", mysql.CHAR(length=36), nullable=False),
        sa.Column("panel_id", mysql.CHAR(length=36), nullable=True),
        sa.Column("dialogue_candidate_id", mysql.CHAR(length=36), nullable=True),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("reading_order", sa.Integer(), nullable=False),
        sa.Column("overlap_ratio", sa.Float(), nullable=False),
        sa.Column("global_x1", sa.Integer(), nullable=False),
        sa.Column("global_y1", sa.Integer(), nullable=False),
        sa.Column("global_x2", sa.Integer(), nullable=False),
        sa.Column("global_y2", sa.Integer(), nullable=False),
        sa.Column("local_x1", sa.Integer(), nullable=True),
        sa.Column("local_y1", sa.Integer(), nullable=True),
        sa.Column("local_x2", sa.Integer(), nullable=True),
        sa.Column("local_y2", sa.Integer(), nullable=True),
        sa.Column("local_polygon_json", mysql.LONGTEXT(), nullable=True),
        sa.Column("candidate_panel_local_ids_json", mysql.LONGTEXT(), nullable=False),
        sa.Column("requires_review", sa.Boolean(), nullable=False),
        sa.CheckConstraint(
            "status IN ('assigned', 'unassigned', 'ambiguous')", name="ck_assoc_status"
        ),
        sa.CheckConstraint(
            "global_x2 > global_x1 AND global_y2 > global_y1", name="ck_assoc_gbbox"
        ),
        sa.CheckConstraint(
            "overlap_ratio >= 0.0 AND overlap_ratio <= 1.0", name="ck_assoc_overlap"
        ),
        sa.CheckConstraint("reading_order >= 1", name="ck_assoc_order"),
        sa.ForeignKeyConstraint(["run_id"], ["processing_runs.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["run_id", "text_region_id"],
            ["text_regions.run_id", "text_regions.id"],
            name="fk_assoc_same_run_region",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["run_id", "panel_id"],
            ["panels.run_id", "panels.id"],
            name="fk_assoc_same_run_panel",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["run_id", "dialogue_candidate_id"],
            ["dialogue_candidates.run_id", "dialogue_candidates.id"],
            name="fk_assoc_same_run_dialogue",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("text_region_id", name="uq_text_associations_region"),
        **_TABLE_OPTS,
    )
    op.create_index(
        "ix_text_associations_run_order", "text_associations", ["run_id", "reading_order"]
    )
    op.create_index("ix_text_associations_panel_id", "text_associations", ["panel_id"])

    op.create_table(
        "artifacts",
        sa.Column("id", mysql.CHAR(length=36), nullable=False),
        sa.Column("run_id", mysql.CHAR(length=36), nullable=False),
        sa.Column("artifact_type", sa.String(length=64), nullable=False),
        sa.Column("relative_path", sa.String(length=1024), nullable=False),
        sa.Column("sha256", sa.String(length=64), nullable=False),
        sa.Column("size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("mime_type", sa.String(length=128), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.CheckConstraint("size_bytes >= 0", name="ck_artifacts_size_nonneg"),
        sa.ForeignKeyConstraint(["run_id"], ["processing_runs.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("run_id", "relative_path", name="uq_artifacts_run_path"),
        **_TABLE_OPTS,
    )
    op.create_index("ix_artifacts_run_type", "artifacts", ["run_id", "artifact_type"])


def downgrade() -> None:
    from alembic import context

    if not context.is_offline_mode():
        from manhwa_ocr.infrastructure.database.migration_guard import (
            assert_destructive_migration_allowed,
        )

        active_db = op.get_bind().execute(sa.text("SELECT DATABASE()")).scalar_one_or_none()
        assert_destructive_migration_allowed(active_db)

    op.drop_table("artifacts")
    op.drop_table("text_associations")
    op.drop_table("dialogue_candidates")
    op.drop_table("text_regions")
    op.drop_table("panels")
    op.drop_table("processing_runs")
    op.drop_table("source_images")
    op.drop_table("chapters")
    op.drop_table("projects")
