from __future__ import annotations

from pathlib import Path
from typing import Protocol
from uuid import UUID

from manhwa_ocr.domain.models.batch import (
    BatchItemStatus,
    BatchJob,
    BatchJobItem,
    BatchJobStatus,
    ChapterPage,
    ZipSecurityLimits,
)


class ZipArchiveExtractor(Protocol):
    def extract_images(
        self,
        zip_path: Path,
        target_dir: Path,
        limits: ZipSecurityLimits,
    ) -> list[Path]: ...


class ChapterPageRepository(Protocol):
    def add_many(self, pages: list[ChapterPage]) -> None: ...

    def list_by_chapter(self, chapter_id: UUID) -> list[ChapterPage]: ...

    def get_by_chapter_and_number(
        self, chapter_id: UUID, page_number: int
    ) -> ChapterPage | None: ...


class BatchJobRepository(Protocol):
    def add_job(self, job: BatchJob, items: list[BatchJobItem]) -> None: ...

    def get_job(self, job_id: UUID) -> BatchJob | None: ...

    def list_jobs(
        self,
        *,
        chapter_id: UUID | None = None,
        status: BatchJobStatus | None = None,
    ) -> list[BatchJob]: ...

    def list_items(self, job_id: UUID) -> list[BatchJobItem]: ...

    def claim_job(self, job_id: UUID, worker_id: str) -> bool: ...

    def claim_next_item(self, job_id: UUID, worker_id: str) -> BatchJobItem | None: ...

    def is_cancel_requested(self, job_id: UUID) -> bool: ...

    def request_cancel(self, job_id: UUID) -> bool: ...

    def mark_item_completed(
        self,
        item_id: UUID,
        *,
        processing_run_id: UUID,
        duration_ms: int,
    ) -> None: ...

    def mark_item_failed(
        self,
        item_id: UUID,
        *,
        processing_run_id: UUID | None,
        duration_ms: int,
        error_message: str,
    ) -> None: ...

    def mark_remaining_cancelled(self, job_id: UUID) -> int: ...

    def mark_running_interrupted(self, job_id: UUID) -> int: ...

    def reset_items_for_retry(
        self,
        job_id: UUID,
        *,
        statuses: tuple[BatchItemStatus, ...],
        include_completed: bool = False,
    ) -> int: ...

    def refresh_job_progress(
        self,
        job_id: UUID,
        *,
        final_status: BatchJobStatus | None = None,
        error_message: str | None = None,
    ) -> BatchJob: ...
