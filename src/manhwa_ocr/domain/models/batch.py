from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from pathlib import Path
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from manhwa_ocr.domain.models.persistence import utc_now

CHAPTER_MANIFEST_SCHEMA_VERSION = "1.0.0"


class BatchMode(StrEnum):
    OCR_ONLY = "ocr_only"
    SEGMENT_ONLY = "segment_only"
    SEGMENT_OCR = "segment_ocr"
    SEGMENT_DIALOGUE_OCR = "segment_dialogue_ocr"


class BatchJobStatus(StrEnum):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    PARTIAL = "partial"
    FAILED = "failed"
    CANCELLED = "cancelled"
    INTERRUPTED = "interrupted"


class BatchItemStatus(StrEnum):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"
    INTERRUPTED = "interrupted"


class ImportSourceKind(StrEnum):
    DIRECTORY = "directory"
    ZIP = "zip"
    FILES = "files"


_NATURAL_CHUNK_RE = re.compile(r"(\d+)")


def natural_sort_key(value: str) -> list[tuple[int, int | str]]:
    parts = _NATURAL_CHUNK_RE.split(value.lower())
    key: list[tuple[int, int | str]] = []
    for part in parts:
        if not part:
            continue
        if part.isdigit():
            key.append((0, int(part)))
        else:
            key.append((1, part))
    return key


class ChapterPage(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: UUID
    chapter_id: UUID
    source_image_id: UUID
    page_number: int = Field(ge=1)
    original_filename: str = Field(min_length=1, max_length=255)
    source_kind: ImportSourceKind
    is_duplicate: bool = False
    created_at: datetime = Field(default_factory=utc_now)


class BatchJob(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: UUID
    project_id: UUID
    chapter_id: UUID
    mode: BatchMode
    status: BatchJobStatus = BatchJobStatus.PENDING
    config_json: dict[str, object] = Field(default_factory=dict)
    total_pages: int = Field(default=0, ge=0)
    processed_pages: int = Field(default=0, ge=0)
    succeeded_pages: int = Field(default=0, ge=0)
    failed_pages: int = Field(default=0, ge=0)
    cancel_requested: bool = False
    worker_id: str | None = Field(default=None, max_length=128)
    lease_owner: str | None = Field(default=None, max_length=128)
    lease_expires_at: datetime | None = None
    heartbeat_at: datetime | None = None
    owner_generation: int = Field(default=0, ge=0)
    error_message: str | None = None
    started_at: datetime | None = None
    completed_at: datetime | None = None
    duration_ms: int | None = Field(default=None, ge=0)
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)


class BatchJobItem(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: UUID
    job_id: UUID
    chapter_page_id: UUID
    source_image_id: UUID
    page_number: int = Field(ge=1)
    status: BatchItemStatus = BatchItemStatus.PENDING
    attempts: int = Field(default=0, ge=0)
    processing_run_id: UUID | None = None
    worker_id: str | None = Field(default=None, max_length=128)
    owner_generation: int = Field(default=0, ge=0)
    started_at: datetime | None = None
    completed_at: datetime | None = None
    duration_ms: int | None = Field(default=None, ge=0)
    error_message: str | None = None
    updated_at: datetime = Field(default_factory=utc_now)


@dataclass(frozen=True)
class ChapterImportResult:
    chapter_id: UUID
    source_kind: ImportSourceKind
    pages_total: int
    pages_imported: int
    pages_skipped_existing: int
    duplicates_detected: int
    pages: list[ChapterPage]


@dataclass(frozen=True)
class ZipSecurityLimits:
    max_files: int = 500
    max_file_bytes: int = 64 * 1024 * 1024
    max_total_bytes: int = 512 * 1024 * 1024
    max_compression_ratio: float = 100.0

    def __post_init__(self) -> None:
        if self.max_files <= 0 or self.max_file_bytes <= 0 or self.max_total_bytes <= 0:
            raise ValueError("ZIP byte and file limits must be positive.")
        if self.max_compression_ratio <= 0:
            raise ValueError("max_compression_ratio must be positive.")


@dataclass(frozen=True)
class ImportChapterRequest:
    project_id: UUID
    chapter_id: UUID
    storage_root: Path
    directory: Path | None = None
    zip_path: Path | None = None
    files: tuple[Path, ...] = ()
    zip_limits: ZipSecurityLimits = ZipSecurityLimits()

    def __post_init__(self) -> None:
        sources = (
            int(self.directory is not None) + int(self.zip_path is not None) + int(bool(self.files))
        )
        if sources != 1:
            raise ValueError(
                "Exactly one import source (directory, zip_path, or files) is required."
            )
