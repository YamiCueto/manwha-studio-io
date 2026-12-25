from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


def utc_now() -> datetime:
    return datetime.now(UTC)


class RunStatus(StrEnum):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"


class RunKind(StrEnum):
    OCR = "ocr"
    SEGMENTATION = "segmentation"


class Project(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: UUID
    name: str = Field(min_length=1, max_length=200)
    slug: str = Field(min_length=1, max_length=120, pattern=r"^[a-z0-9][a-z0-9_-]*$")
    description: str | None = None
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)


class Chapter(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: UUID
    project_id: UUID
    chapter_number: str = Field(min_length=1, max_length=64)
    title: str | None = Field(default=None, max_length=255)
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)


class SourceImage(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: UUID
    chapter_id: UUID
    filename: str = Field(min_length=1, max_length=255)
    relative_path: str | None = Field(default=None, max_length=1024)
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    image_format: str = Field(min_length=1, max_length=16)
    width: int = Field(gt=0)
    height: int = Field(gt=0)
    created_at: datetime = Field(default_factory=utc_now)


class ProcessingRun(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: UUID
    source_image_id: UUID
    run_kind: RunKind
    status: RunStatus = RunStatus.PENDING
    schema_version: str = Field(min_length=1, max_length=32)
    engine_name: str | None = Field(default=None, max_length=64)
    engine_model: str | None = Field(default=None, max_length=128)
    engine_device: str | None = Field(default=None, max_length=32)
    engine_language: str | None = Field(default=None, max_length=32)
    config_json: dict[str, object] = Field(default_factory=dict)
    warnings_json: list[str] = Field(default_factory=list)
    metrics_json: dict[str, object] = Field(default_factory=dict)
    error_message: str | None = None
    started_at: datetime | None = None
    completed_at: datetime | None = None
    created_at: datetime = Field(default_factory=utc_now)


class StoredPanel(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: UUID
    run_id: UUID
    local_id: str = Field(min_length=1, max_length=64)
    reading_order: int = Field(ge=1)
    x1: int = Field(ge=0)
    y1: int = Field(ge=0)
    x2: int = Field(gt=0)
    y2: int = Field(gt=0)
    confidence: float = Field(ge=0.0, le=1.0)
    detection_method: str = Field(min_length=1, max_length=128)
    has_clear_border: bool
    requires_review: bool
    crop_relative_path: str | None = Field(default=None, max_length=1024)


class StoredTextRegion(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: UUID
    run_id: UUID
    local_id: str = Field(min_length=1, max_length=64)
    reading_order: int = Field(ge=1)
    text: str
    confidence: float = Field(ge=0.0, le=1.0)
    polygon_json: list[list[int]]
    region_type: str = Field(default="unclassified", max_length=64)
    speaker_id: str | None = Field(default=None, max_length=128)
    requires_review: bool


class StoredDialogueCandidate(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: UUID
    run_id: UUID
    panel_id: UUID | None = None
    local_id: str = Field(min_length=1, max_length=64)
    kind: str = Field(min_length=1, max_length=64)
    x1: int = Field(ge=0)
    y1: int = Field(ge=0)
    x2: int = Field(gt=0)
    y2: int = Field(gt=0)
    local_x1: int | None = None
    local_y1: int | None = None
    local_x2: int | None = None
    local_y2: int | None = None
    confidence: float = Field(ge=0.0, le=1.0)
    detection_method: str = Field(min_length=1, max_length=128)
    requires_review: bool = True


class StoredTextAssociation(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: UUID
    run_id: UUID
    text_region_id: UUID
    panel_id: UUID | None = None
    dialogue_candidate_id: UUID | None = None
    status: str = Field(pattern=r"^(assigned|unassigned|ambiguous)$")
    reading_order: int = Field(ge=1)
    overlap_ratio: float = Field(ge=0.0, le=1.0)
    global_x1: int = Field(ge=0)
    global_y1: int = Field(ge=0)
    global_x2: int = Field(gt=0)
    global_y2: int = Field(gt=0)
    local_x1: int | None = None
    local_y1: int | None = None
    local_x2: int | None = None
    local_y2: int | None = None
    local_polygon_json: list[list[int]] | None = None
    candidate_panel_local_ids_json: list[str] = Field(default_factory=list)
    requires_review: bool


class Artifact(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: UUID
    run_id: UUID
    artifact_type: str = Field(min_length=1, max_length=64)
    relative_path: str = Field(min_length=1, max_length=1024)
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    size_bytes: int = Field(ge=0)
    mime_type: str | None = Field(default=None, max_length=128)
    created_at: datetime = Field(default_factory=utc_now)
