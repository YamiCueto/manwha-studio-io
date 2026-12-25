from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from manhwa_ocr.domain.models import (
    BatchItemStatus,
    BatchJobStatus,
    BatchMode,
    ImportSourceKind,
    ReadingDirection,
    ReviewedPanel,
    ReviewedRegion,
    RunKind,
    RunStatus,
    SupportedLanguage,
)


class ErrorDetail(BaseModel):
    code: str
    message: str
    details: dict[str, object] = Field(default_factory=dict)


class ErrorEnvelope(BaseModel):
    error: ErrorDetail


class HealthResponse(BaseModel):
    status: str
    database_connected: bool
    alembic_revision: str | None = None
    storage_root_configured: bool
    ocr_device: str = "cpu"
    offline_ready: bool = True


class ProjectCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    slug: str = Field(min_length=1, max_length=120, pattern=r"^[a-z0-9][a-z0-9_-]*$")
    description: str | None = Field(default=None, max_length=2000)


class ProjectResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    slug: str
    description: str | None = None
    created_at: datetime
    updated_at: datetime


class ChapterCreateRequest(BaseModel):
    chapter_number: str = Field(min_length=1, max_length=64)
    title: str | None = Field(default=None, max_length=255)


class ChapterResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    project_id: UUID
    chapter_number: str
    title: str | None = None
    created_at: datetime
    updated_at: datetime


class SourceImageResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    chapter_id: UUID
    filename: str
    sha256: str
    image_format: str
    width: int
    height: int
    created_at: datetime
    content_url: str


class ChapterPageResponse(BaseModel):
    id: UUID
    chapter_id: UUID
    source_image_id: UUID
    page_number: int
    original_filename: str
    source_kind: ImportSourceKind
    is_duplicate: bool
    width: int
    height: int
    image_format: str
    image_url: str
    latest_run_id: UUID | None = None
    latest_item_status: BatchItemStatus | None = None
    has_review: bool = False
    review_version: int = 0
    pending_review_count: int = 0
    created_at: datetime


class PaginatedPagesResponse(BaseModel):
    items: list[ChapterPageResponse]
    total: int
    limit: int
    offset: int


class ChapterImportResponse(BaseModel):
    chapter_id: UUID
    source_kind: ImportSourceKind
    pages_total: int
    pages_imported: int
    pages_skipped_existing: int
    duplicates_detected: int


class JobCreateRequest(BaseModel):
    project_id: UUID
    chapter_id: UUID
    mode: BatchMode
    language: SupportedLanguage | None = None
    reading_order: ReadingDirection = ReadingDirection.LTR
    min_confidence: float = Field(default=0.80, ge=0.0, le=1.0)
    offline: bool = True


class BatchJobItemResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    job_id: UUID
    chapter_page_id: UUID
    source_image_id: UUID
    page_number: int
    status: BatchItemStatus
    attempts: int
    processing_run_id: UUID | None = None
    worker_id: str | None = None
    owner_generation: int
    started_at: datetime | None = None
    completed_at: datetime | None = None
    duration_ms: int | None = None
    error_message: str | None = None
    updated_at: datetime


class BatchJobResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    project_id: UUID
    chapter_id: UUID
    mode: BatchMode
    status: BatchJobStatus
    config_json: dict[str, object]
    total_pages: int
    processed_pages: int
    succeeded_pages: int
    failed_pages: int
    cancel_requested: bool
    worker_id: str | None = None
    lease_owner: str | None = None
    lease_expires_at: datetime | None = None
    heartbeat_at: datetime | None = None
    owner_generation: int
    error_message: str | None = None
    started_at: datetime | None = None
    completed_at: datetime | None = None
    duration_ms: int | None = None
    created_at: datetime
    updated_at: datetime


class BatchJobDetailResponse(BatchJobResponse):
    items: list[BatchJobItemResponse] = Field(default_factory=list)


class PaginatedJobsResponse(BaseModel):
    items: list[BatchJobResponse]
    total: int
    limit: int
    offset: int


class JobActionResponse(BaseModel):
    job_id: UUID
    status: str
    message: str


class RecoverResponse(BaseModel):
    job_id: UUID
    reconciled_items: int


class ArtifactResponse(BaseModel):
    id: UUID
    run_id: UUID
    artifact_type: str
    sha256: str
    size_bytes: int
    mime_type: str | None = None
    created_at: datetime
    content_url: str


class ProcessingRunResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    source_image_id: UUID
    run_kind: RunKind
    status: RunStatus
    schema_version: str
    engine_name: str | None = None
    engine_model: str | None = None
    engine_device: str | None = None
    engine_language: str | None = None
    config_json: dict[str, object]
    warnings_json: list[str]
    metrics_json: dict[str, object]
    error_message: str | None = None
    started_at: datetime | None = None
    completed_at: datetime | None = None
    created_at: datetime


class ProcessingRunDetailResponse(ProcessingRunResponse):
    panels: list[dict[str, object]] = Field(default_factory=list)
    text_regions: list[dict[str, object]] = Field(default_factory=list)
    dialogue_candidates: list[dict[str, object]] = Field(default_factory=list)
    text_associations: list[dict[str, object]] = Field(default_factory=list)
    artifacts: list[ArtifactResponse] = Field(default_factory=list)


class SavePageReviewRequest(BaseModel):
    expected_version: int = Field(ge=0)
    processing_run_id: UUID | None = None
    panels: list[ReviewedPanel] = Field(default_factory=list)
    regions: list[ReviewedRegion] = Field(default_factory=list)
    notes: str | None = Field(default=None, max_length=4000)
    updated_by: str | None = Field(default="local-editor", max_length=128)


class PageReviewResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    project_id: UUID
    chapter_id: UUID
    chapter_page_id: UUID
    processing_run_id: UUID | None = None
    version: int
    panels: list[ReviewedPanel]
    regions: list[ReviewedRegion]
    notes: str | None = None
    updated_by: str | None = None
    created_at: datetime
    updated_at: datetime


class PageReviewRevisionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    review_id: UUID
    version: int
    processing_run_id: UUID | None = None
    panels: list[ReviewedPanel]
    regions: list[ReviewedRegion]
    notes: str | None = None
    updated_by: str | None = None
    created_at: datetime


class PageEditorPayloadResponse(BaseModel):
    page: ChapterPageResponse
    image: SourceImageResponse
    latest_run: ProcessingRunDetailResponse | None = None
    review: PageReviewResponse | None = None


class ChapterExportResponse(BaseModel):
    chapter_id: UUID
    job_id: UUID | None = None
    manifest_filename: str
    is_partial: bool
    manifest: dict[str, object]
