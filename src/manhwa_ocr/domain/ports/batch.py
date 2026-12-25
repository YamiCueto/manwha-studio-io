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

    def claim_job(
        self,
        job_id: UUID,
        worker_id: str,
        *,
        lease_seconds: int = 60,
    ) -> int | None: ...

    def renew_lease(
        self,
        job_id: UUID,
        worker_id: str,
        owner_generation: int,
        *,
        lease_seconds: int = 60,
    ) -> bool: ...

    def is_job_actively_owned(self, job_id: UUID) -> bool: ...

    def assert_job_ownership(
        self,
        job_id: UUID,
        worker_id: str,
        owner_generation: int,
    ) -> None: ...

    def find_next_claimable_job_id(self) -> UUID | None: ...

    def claim_next_item(
        self,
        job_id: UUID,
        worker_id: str,
        owner_generation: int,
    ) -> BatchJobItem | None: ...

    def attach_item_run(
        self,
        item_id: UUID,
        *,
        processing_run_id: UUID,
        worker_id: str,
        owner_generation: int,
    ) -> None: ...

    def is_cancel_requested(self, job_id: UUID) -> bool: ...

    def request_cancel(self, job_id: UUID) -> bool: ...

    def mark_item_completed(
        self,
        item_id: UUID,
        *,
        processing_run_id: UUID,
        duration_ms: int,
        worker_id: str,
        owner_generation: int,
    ) -> None: ...

    def mark_item_failed(
        self,
        item_id: UUID,
        *,
        processing_run_id: UUID | None,
        duration_ms: int,
        error_message: str,
        worker_id: str,
        owner_generation: int,
    ) -> None: ...

    def mark_remaining_cancelled(
        self,
        job_id: UUID,
        *,
        worker_id: str,
        owner_generation: int,
    ) -> int: ...

    def mark_running_interrupted(
        self,
        job_id: UUID,
        *,
        force_expired_only: bool = True,
    ) -> int: ...

    def reconcile_item(
        self,
        item_id: UUID,
        *,
        status: BatchItemStatus,
        error_message: str | None = None,
    ) -> None: ...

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
        worker_id: str | None = None,
        owner_generation: int | None = None,
    ) -> BatchJob: ...
