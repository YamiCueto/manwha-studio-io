from __future__ import annotations

import json
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from manhwa_ocr.domain.models.batch import (
    BatchItemStatus,
    BatchJob,
    BatchJobItem,
    BatchJobStatus,
    BatchMode,
    ChapterPage,
    ImportSourceKind,
)
from manhwa_ocr.infrastructure.database.orm import (
    BatchJobItemOrm,
    BatchJobOrm,
    ChapterPageOrm,
)


def _to_naive_utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value
    return value.astimezone(UTC).replace(tzinfo=None)


def _from_naive_utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def _now_naive() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def chapter_page_to_orm(model: ChapterPage) -> ChapterPageOrm:
    return ChapterPageOrm(
        id=str(model.id),
        chapter_id=str(model.chapter_id),
        source_image_id=str(model.source_image_id),
        page_number=model.page_number,
        original_filename=model.original_filename,
        source_kind=model.source_kind.value,
        is_duplicate=model.is_duplicate,
        created_at=_to_naive_utc(model.created_at),
    )


def chapter_page_from_orm(row: ChapterPageOrm) -> ChapterPage:
    return ChapterPage(
        id=UUID(row.id),
        chapter_id=UUID(row.chapter_id),
        source_image_id=UUID(row.source_image_id),
        page_number=row.page_number,
        original_filename=row.original_filename,
        source_kind=ImportSourceKind(row.source_kind),
        is_duplicate=bool(row.is_duplicate),
        created_at=_from_naive_utc(row.created_at),
    )


def batch_job_to_orm(model: BatchJob) -> BatchJobOrm:
    return BatchJobOrm(
        id=str(model.id),
        project_id=str(model.project_id),
        chapter_id=str(model.chapter_id),
        mode=model.mode.value,
        status=model.status.value,
        config_json=json.dumps(model.config_json, ensure_ascii=False),
        total_pages=model.total_pages,
        processed_pages=model.processed_pages,
        succeeded_pages=model.succeeded_pages,
        failed_pages=model.failed_pages,
        cancel_requested=model.cancel_requested,
        worker_id=model.worker_id,
        error_message=model.error_message,
        started_at=_to_naive_utc(model.started_at),
        completed_at=_to_naive_utc(model.completed_at),
        duration_ms=model.duration_ms,
        created_at=_to_naive_utc(model.created_at),
        updated_at=_to_naive_utc(model.updated_at),
    )


def batch_job_from_orm(row: BatchJobOrm) -> BatchJob:
    return BatchJob(
        id=UUID(row.id),
        project_id=UUID(row.project_id),
        chapter_id=UUID(row.chapter_id),
        mode=BatchMode(row.mode),
        status=BatchJobStatus(row.status),
        config_json=json.loads(row.config_json),
        total_pages=row.total_pages,
        processed_pages=row.processed_pages,
        succeeded_pages=row.succeeded_pages,
        failed_pages=row.failed_pages,
        cancel_requested=bool(row.cancel_requested),
        worker_id=row.worker_id,
        error_message=row.error_message,
        started_at=_from_naive_utc(row.started_at),
        completed_at=_from_naive_utc(row.completed_at),
        duration_ms=row.duration_ms,
        created_at=_from_naive_utc(row.created_at),
        updated_at=_from_naive_utc(row.updated_at),
    )


def batch_item_to_orm(model: BatchJobItem) -> BatchJobItemOrm:
    return BatchJobItemOrm(
        id=str(model.id),
        job_id=str(model.job_id),
        chapter_page_id=str(model.chapter_page_id),
        source_image_id=str(model.source_image_id),
        page_number=model.page_number,
        status=model.status.value,
        attempts=model.attempts,
        processing_run_id=(
            str(model.processing_run_id) if model.processing_run_id is not None else None
        ),
        worker_id=model.worker_id,
        started_at=_to_naive_utc(model.started_at),
        completed_at=_to_naive_utc(model.completed_at),
        duration_ms=model.duration_ms,
        error_message=model.error_message,
        updated_at=_to_naive_utc(model.updated_at),
    )


def batch_item_from_orm(row: BatchJobItemOrm) -> BatchJobItem:
    return BatchJobItem(
        id=UUID(row.id),
        job_id=UUID(row.job_id),
        chapter_page_id=UUID(row.chapter_page_id),
        source_image_id=UUID(row.source_image_id),
        page_number=row.page_number,
        status=BatchItemStatus(row.status),
        attempts=row.attempts,
        processing_run_id=(
            UUID(row.processing_run_id) if row.processing_run_id is not None else None
        ),
        worker_id=row.worker_id,
        started_at=_from_naive_utc(row.started_at),
        completed_at=_from_naive_utc(row.completed_at),
        duration_ms=row.duration_ms,
        error_message=row.error_message,
        updated_at=_from_naive_utc(row.updated_at),
    )


class SqlAlchemyChapterPageRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def add_many(self, pages: list[ChapterPage]) -> None:
        for page in pages:
            self._session.add(chapter_page_to_orm(page))

    def list_by_chapter(self, chapter_id: UUID) -> list[ChapterPage]:
        stmt = (
            select(ChapterPageOrm)
            .where(ChapterPageOrm.chapter_id == str(chapter_id))
            .order_by(ChapterPageOrm.page_number.asc())
        )
        return [chapter_page_from_orm(row) for row in self._session.scalars(stmt).all()]

    def get_by_chapter_and_number(self, chapter_id: UUID, page_number: int) -> ChapterPage | None:
        stmt = select(ChapterPageOrm).where(
            ChapterPageOrm.chapter_id == str(chapter_id),
            ChapterPageOrm.page_number == page_number,
        )
        row = self._session.scalars(stmt).first()
        return chapter_page_from_orm(row) if row is not None else None


class SqlAlchemyBatchJobRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def add_job(self, job: BatchJob, items: list[BatchJobItem]) -> None:
        self._session.add(batch_job_to_orm(job))
        self._session.flush()
        for item in items:
            self._session.add(batch_item_to_orm(item))

    def get_job(self, job_id: UUID) -> BatchJob | None:
        row = self._session.get(BatchJobOrm, str(job_id))
        return batch_job_from_orm(row) if row is not None else None

    def list_jobs(
        self,
        *,
        chapter_id: UUID | None = None,
        status: BatchJobStatus | None = None,
    ) -> list[BatchJob]:
        stmt = select(BatchJobOrm)
        if chapter_id is not None:
            stmt = stmt.where(BatchJobOrm.chapter_id == str(chapter_id))
        if status is not None:
            stmt = stmt.where(BatchJobOrm.status == status.value)
        stmt = stmt.order_by(BatchJobOrm.created_at.desc())
        return [batch_job_from_orm(row) for row in self._session.scalars(stmt).all()]

    def list_items(self, job_id: UUID) -> list[BatchJobItem]:
        stmt = (
            select(BatchJobItemOrm)
            .where(BatchJobItemOrm.job_id == str(job_id))
            .order_by(BatchJobItemOrm.page_number.asc())
        )
        return [batch_item_from_orm(row) for row in self._session.scalars(stmt).all()]

    def claim_job(self, job_id: UUID, worker_id: str) -> bool:
        now = _now_naive()
        stmt = (
            update(BatchJobOrm)
            .where(
                BatchJobOrm.id == str(job_id),
                BatchJobOrm.status.in_(
                    [BatchJobStatus.PENDING.value, BatchJobStatus.INTERRUPTED.value]
                ),
            )
            .values(
                status=BatchJobStatus.RUNNING.value,
                worker_id=worker_id,
                cancel_requested=False,
                started_at=now,
                updated_at=now,
            )
        )
        result = self._session.execute(stmt)
        return int(result.rowcount or 0) == 1

    def claim_next_item(self, job_id: UUID, worker_id: str) -> BatchJobItem | None:
        stmt = (
            select(BatchJobItemOrm)
            .where(
                BatchJobItemOrm.job_id == str(job_id),
                BatchJobItemOrm.status == BatchItemStatus.PENDING.value,
            )
            .order_by(BatchJobItemOrm.page_number.asc())
            .limit(1)
            .with_for_update()
        )
        row = self._session.scalars(stmt).first()
        if row is None:
            return None
        now = _now_naive()
        row.status = BatchItemStatus.RUNNING.value
        row.worker_id = worker_id
        row.attempts = row.attempts + 1
        row.started_at = now
        row.completed_at = None
        row.duration_ms = None
        row.error_message = None
        row.updated_at = now
        self._session.flush()
        return batch_item_from_orm(row)

    def is_cancel_requested(self, job_id: UUID) -> bool:
        stmt = select(BatchJobOrm.cancel_requested).where(BatchJobOrm.id == str(job_id))
        return bool(self._session.execute(stmt).scalar_one_or_none())

    def request_cancel(self, job_id: UUID) -> bool:
        now = _now_naive()
        stmt = (
            update(BatchJobOrm)
            .where(
                BatchJobOrm.id == str(job_id),
                BatchJobOrm.status.in_(
                    [
                        BatchJobStatus.PENDING.value,
                        BatchJobStatus.RUNNING.value,
                        BatchJobStatus.INTERRUPTED.value,
                    ]
                ),
            )
            .values(cancel_requested=True, updated_at=now)
        )
        result = self._session.execute(stmt)
        return int(result.rowcount or 0) == 1

    def mark_item_completed(
        self,
        item_id: UUID,
        *,
        processing_run_id: UUID,
        duration_ms: int,
    ) -> None:
        row = self._session.get(BatchJobItemOrm, str(item_id))
        if row is None:
            raise LookupError(f"BatchJobItem not found: {item_id}")
        now = _now_naive()
        row.status = BatchItemStatus.COMPLETED.value
        row.processing_run_id = str(processing_run_id)
        row.completed_at = now
        row.duration_ms = max(duration_ms, 0)
        row.error_message = None
        row.updated_at = now

    def mark_item_failed(
        self,
        item_id: UUID,
        *,
        processing_run_id: UUID | None,
        duration_ms: int,
        error_message: str,
    ) -> None:
        row = self._session.get(BatchJobItemOrm, str(item_id))
        if row is None:
            raise LookupError(f"BatchJobItem not found: {item_id}")
        now = _now_naive()
        row.status = BatchItemStatus.FAILED.value
        row.processing_run_id = (
            str(processing_run_id) if processing_run_id is not None else row.processing_run_id
        )
        row.completed_at = now
        row.duration_ms = max(duration_ms, 0)
        row.error_message = error_message[:2000]
        row.updated_at = now

    def mark_remaining_cancelled(self, job_id: UUID) -> int:
        now = _now_naive()
        stmt = (
            update(BatchJobItemOrm)
            .where(
                BatchJobItemOrm.job_id == str(job_id),
                BatchJobItemOrm.status.in_(
                    [BatchItemStatus.PENDING.value, BatchItemStatus.INTERRUPTED.value]
                ),
            )
            .values(status=BatchItemStatus.CANCELLED.value, updated_at=now, completed_at=now)
        )
        result = self._session.execute(stmt)
        return int(result.rowcount or 0)

    def mark_running_interrupted(self, job_id: UUID) -> int:
        now = _now_naive()
        item_stmt = (
            update(BatchJobItemOrm)
            .where(
                BatchJobItemOrm.job_id == str(job_id),
                BatchJobItemOrm.status == BatchItemStatus.RUNNING.value,
            )
            .values(status=BatchItemStatus.INTERRUPTED.value, updated_at=now)
        )
        result = self._session.execute(item_stmt)
        job_row = self._session.get(BatchJobOrm, str(job_id))
        if job_row is not None and job_row.status == BatchJobStatus.RUNNING.value:
            job_row.status = BatchJobStatus.INTERRUPTED.value
            job_row.worker_id = None
            job_row.updated_at = now
        return int(result.rowcount or 0)

    def reset_items_for_retry(
        self,
        job_id: UUID,
        *,
        statuses: tuple[BatchItemStatus, ...],
        include_completed: bool = False,
    ) -> int:
        target_statuses = {status.value for status in statuses}
        if include_completed:
            target_statuses.add(BatchItemStatus.COMPLETED.value)
        now = _now_naive()
        stmt = (
            update(BatchJobItemOrm)
            .where(
                BatchJobItemOrm.job_id == str(job_id),
                BatchJobItemOrm.status.in_(list(target_statuses)),
            )
            .values(
                status=BatchItemStatus.PENDING.value,
                worker_id=None,
                error_message=None,
                completed_at=None,
                duration_ms=None,
                updated_at=now,
            )
        )
        result = self._session.execute(stmt)
        count = int(result.rowcount or 0)
        if count > 0:
            job_row = self._session.get(BatchJobOrm, str(job_id))
            if job_row is not None:
                job_row.status = BatchJobStatus.PENDING.value
                job_row.cancel_requested = False
                job_row.worker_id = None
                job_row.completed_at = None
                job_row.error_message = None
                job_row.updated_at = now
        return count

    def refresh_job_progress(
        self,
        job_id: UUID,
        *,
        final_status: BatchJobStatus | None = None,
        error_message: str | None = None,
    ) -> BatchJob:
        job_row = self._session.get(BatchJobOrm, str(job_id))
        if job_row is None:
            raise LookupError(f"BatchJob not found: {job_id}")
        items = self._session.scalars(
            select(BatchJobItemOrm).where(BatchJobItemOrm.job_id == str(job_id))
        ).all()
        succeeded = sum(1 for item in items if item.status == BatchItemStatus.COMPLETED.value)
        failed = sum(1 for item in items if item.status == BatchItemStatus.FAILED.value)
        cancelled = sum(1 for item in items if item.status == BatchItemStatus.CANCELLED.value)
        processed = succeeded + failed + cancelled
        now = _now_naive()
        job_row.total_pages = len(items)
        job_row.processed_pages = processed
        job_row.succeeded_pages = succeeded
        job_row.failed_pages = failed
        job_row.updated_at = now
        if error_message is not None:
            job_row.error_message = error_message[:2000]
        if final_status is not None:
            job_row.status = final_status.value
            job_row.worker_id = None
            job_row.completed_at = now
            if job_row.started_at is not None:
                delta_ms = round((now - job_row.started_at).total_seconds() * 1000)
                job_row.duration_ms = max(delta_ms, 0)
        self._session.flush()
        return batch_job_from_orm(job_row)
