from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.mysql import CHAR, LONGTEXT
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

_TABLE_ARGS_BASE = {
    "mysql_engine": "InnoDB",
    "mysql_charset": "utf8mb4",
    "mysql_collate": "utf8mb4_unicode_ci",
}

UuidColumn = String(36).with_variant(CHAR(36), "mysql")
JsonTextColumn = Text().with_variant(LONGTEXT(), "mysql")
UtcDateTime = DateTime(timezone=False)


class Base(DeclarativeBase):
    pass


class ProjectOrm(Base):
    __tablename__ = "projects"
    __table_args__ = (
        UniqueConstraint("slug", name="uq_projects_slug"),
        _TABLE_ARGS_BASE,
    )

    id: Mapped[str] = mapped_column(UuidColumn, primary_key=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    slug: Mapped[str] = mapped_column(String(120), nullable=False)
    description: Mapped[str | None] = mapped_column(Text(), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(UtcDateTime, nullable=False)


class ChapterOrm(Base):
    __tablename__ = "chapters"
    __table_args__ = (
        UniqueConstraint("project_id", "chapter_number", name="uq_chapters_project_number"),
        Index("ix_chapters_project_id", "project_id"),
        _TABLE_ARGS_BASE,
    )

    id: Mapped[str] = mapped_column(UuidColumn, primary_key=True)
    project_id: Mapped[str] = mapped_column(
        UuidColumn, ForeignKey("projects.id", ondelete="RESTRICT"), nullable=False
    )
    chapter_number: Mapped[str] = mapped_column(String(64), nullable=False)
    title: Mapped[str | None] = mapped_column(String(255), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(UtcDateTime, nullable=False)


class SourceImageOrm(Base):
    __tablename__ = "source_images"
    __table_args__ = (
        UniqueConstraint("chapter_id", "sha256", name="uq_source_images_chapter_sha256"),
        CheckConstraint("width > 0", name="ck_source_images_width_pos"),
        CheckConstraint("height > 0", name="ck_source_images_height_pos"),
        Index("ix_source_images_chapter_id", "chapter_id"),
        Index("ix_source_images_sha256", "sha256"),
        _TABLE_ARGS_BASE,
    )

    id: Mapped[str] = mapped_column(UuidColumn, primary_key=True)
    chapter_id: Mapped[str] = mapped_column(
        UuidColumn, ForeignKey("chapters.id", ondelete="RESTRICT"), nullable=False
    )
    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    relative_path: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    image_format: Mapped[str] = mapped_column(String(16), nullable=False)
    width: Mapped[int] = mapped_column(Integer, nullable=False)
    height: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, nullable=False)


class ProcessingRunOrm(Base):
    __tablename__ = "processing_runs"
    __table_args__ = (
        CheckConstraint("run_kind IN ('ocr', 'segmentation')", name="ck_runs_kind"),
        CheckConstraint(
            "status IN ('pending', 'running', 'completed', 'failed')", name="ck_runs_status"
        ),
        Index("ix_processing_runs_source_image_id", "source_image_id"),
        Index("ix_processing_runs_status", "status"),
        Index("ix_processing_runs_created_at", "created_at"),
        _TABLE_ARGS_BASE,
    )

    id: Mapped[str] = mapped_column(UuidColumn, primary_key=True)
    source_image_id: Mapped[str] = mapped_column(
        UuidColumn, ForeignKey("source_images.id", ondelete="RESTRICT"), nullable=False
    )
    run_kind: Mapped[str] = mapped_column(String(32), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    schema_version: Mapped[str] = mapped_column(String(32), nullable=False)
    engine_name: Mapped[str | None] = mapped_column(String(64), nullable=True)
    engine_model: Mapped[str | None] = mapped_column(String(128), nullable=True)
    engine_device: Mapped[str | None] = mapped_column(String(32), nullable=True)
    engine_language: Mapped[str | None] = mapped_column(String(32), nullable=True)
    config_json: Mapped[str] = mapped_column(JsonTextColumn, nullable=False)
    warnings_json: Mapped[str] = mapped_column(JsonTextColumn, nullable=False)
    metrics_json: Mapped[str] = mapped_column(JsonTextColumn, nullable=False)
    error_message: Mapped[str | None] = mapped_column(Text(), nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(UtcDateTime, nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(UtcDateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, nullable=False)


class PanelOrm(Base):
    __tablename__ = "panels"
    __table_args__ = (
        UniqueConstraint("run_id", "id", name="uq_panels_run_id_id"),
        UniqueConstraint("run_id", "local_id", name="uq_panels_run_local_id"),
        CheckConstraint("x2 > x1 AND y2 > y1", name="ck_panels_bbox_valid"),
        CheckConstraint("confidence >= 0.0 AND confidence <= 1.0", name="ck_panels_conf"),
        CheckConstraint("reading_order >= 1", name="ck_panels_order"),
        Index("ix_panels_run_order", "run_id", "reading_order"),
        _TABLE_ARGS_BASE,
    )

    id: Mapped[str] = mapped_column(UuidColumn, primary_key=True)
    run_id: Mapped[str] = mapped_column(
        UuidColumn, ForeignKey("processing_runs.id", ondelete="CASCADE"), nullable=False
    )
    local_id: Mapped[str] = mapped_column(String(64), nullable=False)
    reading_order: Mapped[int] = mapped_column(Integer, nullable=False)
    x1: Mapped[int] = mapped_column(Integer, nullable=False)
    y1: Mapped[int] = mapped_column(Integer, nullable=False)
    x2: Mapped[int] = mapped_column(Integer, nullable=False)
    y2: Mapped[int] = mapped_column(Integer, nullable=False)
    confidence: Mapped[float] = mapped_column(Float, nullable=False)
    detection_method: Mapped[str] = mapped_column(String(128), nullable=False)
    has_clear_border: Mapped[bool] = mapped_column(Boolean, nullable=False)
    requires_review: Mapped[bool] = mapped_column(Boolean, nullable=False)
    crop_relative_path: Mapped[str | None] = mapped_column(String(1024), nullable=True)


class TextRegionOrm(Base):
    __tablename__ = "text_regions"
    __table_args__ = (
        UniqueConstraint("run_id", "id", name="uq_text_regions_run_id_id"),
        UniqueConstraint("run_id", "local_id", name="uq_text_regions_run_local_id"),
        CheckConstraint("confidence >= 0.0 AND confidence <= 1.0", name="ck_text_regions_conf"),
        CheckConstraint("reading_order >= 1", name="ck_text_regions_order"),
        Index("ix_text_regions_run_order", "run_id", "reading_order"),
        _TABLE_ARGS_BASE,
    )

    id: Mapped[str] = mapped_column(UuidColumn, primary_key=True)
    run_id: Mapped[str] = mapped_column(
        UuidColumn, ForeignKey("processing_runs.id", ondelete="CASCADE"), nullable=False
    )
    local_id: Mapped[str] = mapped_column(String(64), nullable=False)
    reading_order: Mapped[int] = mapped_column(Integer, nullable=False)
    text: Mapped[str] = mapped_column(Text(), nullable=False)
    confidence: Mapped[float] = mapped_column(Float, nullable=False)
    polygon_json: Mapped[str] = mapped_column(JsonTextColumn, nullable=False)
    region_type: Mapped[str] = mapped_column(String(64), nullable=False)
    speaker_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    requires_review: Mapped[bool] = mapped_column(Boolean, nullable=False)


class DialogueCandidateOrm(Base):
    __tablename__ = "dialogue_candidates"
    __table_args__ = (
        UniqueConstraint("run_id", "id", name="uq_dialogue_run_id_id"),
        UniqueConstraint("run_id", "local_id", name="uq_dialogue_run_local_id"),
        ForeignKeyConstraint(
            ["run_id", "panel_id"],
            ["panels.run_id", "panels.id"],
            name="fk_dialogue_same_run_panel",
            ondelete="CASCADE",
        ),
        CheckConstraint("x2 > x1 AND y2 > y1", name="ck_dialogue_bbox_valid"),
        CheckConstraint("confidence >= 0.0 AND confidence <= 1.0", name="ck_dialogue_conf"),
        Index("ix_dialogue_candidates_run_id", "run_id"),
        _TABLE_ARGS_BASE,
    )

    id: Mapped[str] = mapped_column(UuidColumn, primary_key=True)
    run_id: Mapped[str] = mapped_column(
        UuidColumn, ForeignKey("processing_runs.id", ondelete="CASCADE"), nullable=False
    )
    panel_id: Mapped[str | None] = mapped_column(UuidColumn, nullable=True)
    local_id: Mapped[str] = mapped_column(String(64), nullable=False)
    kind: Mapped[str] = mapped_column(String(64), nullable=False)
    x1: Mapped[int] = mapped_column(Integer, nullable=False)
    y1: Mapped[int] = mapped_column(Integer, nullable=False)
    x2: Mapped[int] = mapped_column(Integer, nullable=False)
    y2: Mapped[int] = mapped_column(Integer, nullable=False)
    local_x1: Mapped[int | None] = mapped_column(Integer, nullable=True)
    local_y1: Mapped[int | None] = mapped_column(Integer, nullable=True)
    local_x2: Mapped[int | None] = mapped_column(Integer, nullable=True)
    local_y2: Mapped[int | None] = mapped_column(Integer, nullable=True)
    confidence: Mapped[float] = mapped_column(Float, nullable=False)
    detection_method: Mapped[str] = mapped_column(String(128), nullable=False)
    requires_review: Mapped[bool] = mapped_column(Boolean, nullable=False)


class TextAssociationOrm(Base):
    __tablename__ = "text_associations"
    __table_args__ = (
        UniqueConstraint("text_region_id", name="uq_text_associations_region"),
        ForeignKeyConstraint(
            ["run_id", "text_region_id"],
            ["text_regions.run_id", "text_regions.id"],
            name="fk_assoc_same_run_region",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["run_id", "panel_id"],
            ["panels.run_id", "panels.id"],
            name="fk_assoc_same_run_panel",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["run_id", "dialogue_candidate_id"],
            ["dialogue_candidates.run_id", "dialogue_candidates.id"],
            name="fk_assoc_same_run_dialogue",
            ondelete="CASCADE",
        ),
        CheckConstraint(
            "status IN ('assigned', 'unassigned', 'ambiguous')", name="ck_assoc_status"
        ),
        CheckConstraint("global_x2 > global_x1 AND global_y2 > global_y1", name="ck_assoc_gbbox"),
        CheckConstraint("overlap_ratio >= 0.0 AND overlap_ratio <= 1.0", name="ck_assoc_overlap"),
        CheckConstraint("reading_order >= 1", name="ck_assoc_order"),
        Index("ix_text_associations_run_order", "run_id", "reading_order"),
        Index("ix_text_associations_panel_id", "panel_id"),
        _TABLE_ARGS_BASE,
    )

    id: Mapped[str] = mapped_column(UuidColumn, primary_key=True)
    run_id: Mapped[str] = mapped_column(
        UuidColumn, ForeignKey("processing_runs.id", ondelete="CASCADE"), nullable=False
    )
    text_region_id: Mapped[str] = mapped_column(UuidColumn, nullable=False)
    panel_id: Mapped[str | None] = mapped_column(UuidColumn, nullable=True)
    dialogue_candidate_id: Mapped[str | None] = mapped_column(UuidColumn, nullable=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    reading_order: Mapped[int] = mapped_column(Integer, nullable=False)
    overlap_ratio: Mapped[float] = mapped_column(Float, nullable=False)
    global_x1: Mapped[int] = mapped_column(Integer, nullable=False)
    global_y1: Mapped[int] = mapped_column(Integer, nullable=False)
    global_x2: Mapped[int] = mapped_column(Integer, nullable=False)
    global_y2: Mapped[int] = mapped_column(Integer, nullable=False)
    local_x1: Mapped[int | None] = mapped_column(Integer, nullable=True)
    local_y1: Mapped[int | None] = mapped_column(Integer, nullable=True)
    local_x2: Mapped[int | None] = mapped_column(Integer, nullable=True)
    local_y2: Mapped[int | None] = mapped_column(Integer, nullable=True)
    local_polygon_json: Mapped[str | None] = mapped_column(JsonTextColumn, nullable=True)
    candidate_panel_local_ids_json: Mapped[str] = mapped_column(JsonTextColumn, nullable=False)
    requires_review: Mapped[bool] = mapped_column(Boolean, nullable=False)


class ArtifactOrm(Base):
    __tablename__ = "artifacts"
    __table_args__ = (
        UniqueConstraint("run_id", "relative_path", name="uq_artifacts_run_path"),
        CheckConstraint("size_bytes >= 0", name="ck_artifacts_size_nonneg"),
        Index("ix_artifacts_run_type", "run_id", "artifact_type"),
        _TABLE_ARGS_BASE,
    )

    id: Mapped[str] = mapped_column(UuidColumn, primary_key=True)
    run_id: Mapped[str] = mapped_column(
        UuidColumn, ForeignKey("processing_runs.id", ondelete="CASCADE"), nullable=False
    )
    artifact_type: Mapped[str] = mapped_column(String(64), nullable=False)
    relative_path: Mapped[str] = mapped_column(String(1024), nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    mime_type: Mapped[str | None] = mapped_column(String(128), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, nullable=False)
