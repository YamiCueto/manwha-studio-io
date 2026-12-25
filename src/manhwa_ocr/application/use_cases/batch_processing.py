from __future__ import annotations

import socket
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from uuid import UUID, uuid4

from manhwa_ocr.application.use_cases.extract_text import ExtractTextUseCase
from manhwa_ocr.application.use_cases.hybrid_persistence import HybridRunPersister
from manhwa_ocr.application.use_cases.segment_panels import SegmentPanelsUseCase
from manhwa_ocr.domain.models import (
    BatchItemStatus,
    BatchJob,
    BatchJobItem,
    BatchJobStatus,
    BatchMode,
    ExtractionRequest,
    PersistenceError,
    ReadingDirection,
    RunKind,
    SegmentationRequest,
    SupportedLanguage,
)
from manhwa_ocr.domain.ports import OcrEngine


@dataclass(frozen=True)
class BatchExecutionOptions:
    mode: BatchMode
    language: SupportedLanguage | None = None
    reading_order: ReadingDirection = ReadingDirection.LTR
    min_confidence: float = 0.80
    offline: bool = False

    def __post_init__(self) -> None:
        if not 0.0 <= self.min_confidence <= 1.0:
            raise ValueError("min_confidence must be between 0.0 and 1.0.")
        needs_ocr = self.mode != BatchMode.SEGMENT_ONLY
        if needs_ocr and self.language is None:
            raise ValueError(f"language is required for mode '{self.mode.value}'.")

    def to_config_dict(self) -> dict[str, object]:
        return {
            "mode": self.mode.value,
            "language": self.language.value if self.language else None,
            "reading_order": self.reading_order.value,
            "min_confidence": self.min_confidence,
            "offline": self.offline,
        }

    @classmethod
    def from_config_dict(cls, mode: BatchMode, data: dict[str, object]) -> BatchExecutionOptions:
        raw_lang = data.get("language")
        return cls(
            mode=mode,
            language=SupportedLanguage(str(raw_lang)) if raw_lang else None,
            reading_order=ReadingDirection(str(data.get("reading_order", "ltr"))),
            min_confidence=float(data.get("min_confidence", 0.80)),
            offline=bool(data.get("offline", False)),
        )


def default_worker_id() -> str:
    return f"{socket.gethostname()}-{uuid4().hex[:8]}"


class BatchProcessingUseCase:
    def __init__(
        self,
        *,
        uow_factory,
        storage_root: Path,
        artifact_path_resolver: Callable[[Path, str], Path],
        ocr_engine_factory: Callable[[bool], OcrEngine],
        extract_use_case_factory: Callable[[OcrEngine], ExtractTextUseCase],
        segment_use_case_factory: Callable[[Callable[[], OcrEngine]], SegmentPanelsUseCase],
    ) -> None:
        self._uow_factory = uow_factory
        self._storage_root = storage_root.expanduser().resolve()
        self._artifact_path_resolver = artifact_path_resolver
        self._ocr_engine_factory = ocr_engine_factory
        self._extract_use_case_factory = extract_use_case_factory
        self._segment_use_case_factory = segment_use_case_factory

    def create_job(
        self,
        *,
        project_id: UUID,
        chapter_id: UUID,
        options: BatchExecutionOptions,
    ) -> BatchJob:
        with self._uow_factory() as uow:
            project = uow.projects.get_by_id(project_id)
            if project is None:
                raise PersistenceError(f"Project not found: {project_id}")
            chapter = uow.chapters.get_by_id(chapter_id)
            if chapter is None:
                raise PersistenceError(f"Chapter not found: {chapter_id}")
            if chapter.project_id != project_id:
                raise PersistenceError(
                    f"Chapter '{chapter_id}' does not belong to project '{project_id}'."
                )
            pages = uow.chapter_pages.list_by_chapter(chapter_id)
            if not pages:
                raise PersistenceError(f"Chapter '{chapter_id}' has no imported pages.")

            job_id = uuid4()
            job = BatchJob(
                id=job_id,
                project_id=project_id,
                chapter_id=chapter_id,
                mode=options.mode,
                status=BatchJobStatus.PENDING,
                config_json=options.to_config_dict(),
                total_pages=len(pages),
            )
            items = [
                BatchJobItem(
                    id=uuid4(),
                    job_id=job_id,
                    chapter_page_id=page.id,
                    source_image_id=page.source_image_id,
                    page_number=page.page_number,
                    status=BatchItemStatus.PENDING,
                )
                for page in pages
            ]
            uow.batch_jobs.add_job(job, items)
            uow.commit()
            return job

    def run_job(self, job_id: UUID, *, worker_id: str | None = None) -> BatchJob:
        active_worker = worker_id or default_worker_id()
        with self._uow_factory() as uow:
            job = uow.batch_jobs.get_job(job_id)
            if job is None:
                raise PersistenceError(f"BatchJob not found: {job_id}")
            claimed = uow.batch_jobs.claim_job(job_id, active_worker)
            uow.commit()
        if not claimed:
            raise PersistenceError(
                f"BatchJob '{job_id}' could not be claimed (status={job.status.value})."
            )

        options = BatchExecutionOptions.from_config_dict(job.mode, job.config_json)
        persister = HybridRunPersister(self._uow_factory)
        shared_engine: OcrEngine | None = None

        def get_shared_engine() -> OcrEngine:
            nonlocal shared_engine
            if shared_engine is None:
                shared_engine = self._ocr_engine_factory(options.offline)
            return shared_engine

        extract_uc: ExtractTextUseCase | None = None
        segment_uc = self._segment_use_case_factory(get_shared_engine)

        cancelled = False
        while True:
            with self._uow_factory() as uow:
                if uow.batch_jobs.is_cancel_requested(job_id):
                    uow.batch_jobs.mark_remaining_cancelled(job_id)
                    uow.commit()
                    cancelled = True
                    break
                item = uow.batch_jobs.claim_next_item(job_id, active_worker)
                uow.commit()
            if item is None:
                break

            item_started = time.perf_counter()
            run_id = uuid4()
            try:
                with self._uow_factory() as uow:
                    src = uow.source_images.get_by_id(item.source_image_id)
                if src is None or not src.relative_path:
                    raise PersistenceError(f"Source image metadata missing for item {item.id}.")
                input_path = self._artifact_path_resolver(self._storage_root, src.relative_path)
                image_out = (
                    self._storage_root
                    / "projects"
                    / str(job.project_id)
                    / "chapters"
                    / str(job.chapter_id)
                    / "images"
                    / str(src.id)
                )

                if options.mode == BatchMode.OCR_ONLY:
                    persister.create_pending_run(
                        run_id=run_id,
                        source_image_id=src.id,
                        run_kind=RunKind.OCR,
                        config_json={**options.to_config_dict(), "batch_job_id": str(job_id)},
                    )
                    persister.mark_running(run_id)
                    if extract_uc is None:
                        extract_uc = self._extract_use_case_factory(get_shared_engine())
                    ocr_artifacts = extract_uc.execute(
                        ExtractionRequest(
                            input_path=input_path,
                            output_dir=image_out,
                            language=options.language,
                            min_confidence=options.min_confidence,
                            device="cpu",
                            run_id=str(run_id),
                        )
                    )
                    persister.complete_ocr_run(
                        artifacts=ocr_artifacts, storage_root=self._storage_root
                    )
                else:
                    run_ocr = options.mode in {
                        BatchMode.SEGMENT_OCR,
                        BatchMode.SEGMENT_DIALOGUE_OCR,
                    }
                    detect_dialogue = options.mode == BatchMode.SEGMENT_DIALOGUE_OCR
                    persister.create_pending_run(
                        run_id=run_id,
                        source_image_id=src.id,
                        run_kind=RunKind.SEGMENTATION,
                        config_json={**options.to_config_dict(), "batch_job_id": str(job_id)},
                    )
                    persister.mark_running(run_id)
                    seg_artifacts = segment_uc.execute(
                        SegmentationRequest(
                            input_path=input_path,
                            output_dir=image_out,
                            reading_order=options.reading_order,
                            detect_dialogue=detect_dialogue,
                            run_ocr=run_ocr,
                            language=options.language if run_ocr else None,
                            offline=options.offline,
                            min_confidence=options.min_confidence,
                            run_id=str(run_id),
                        )
                    )
                    persister.complete_segmentation_run(
                        artifacts=seg_artifacts, storage_root=self._storage_root
                    )

                elapsed_ms = max(round((time.perf_counter() - item_started) * 1000), 0)
                with self._uow_factory() as uow:
                    uow.batch_jobs.mark_item_completed(
                        item.id, processing_run_id=run_id, duration_ms=elapsed_ms
                    )
                    uow.batch_jobs.refresh_job_progress(job_id)
                    uow.commit()
            except Exception as exc:
                elapsed_ms = max(round((time.perf_counter() - item_started) * 1000), 0)
                with self._uow_factory() as uow:
                    existing_run = uow.runs.get_by_id(run_id)
                if existing_run is not None:
                    persister.mark_failed(run_id, str(exc))
                with self._uow_factory() as uow:
                    uow.batch_jobs.mark_item_failed(
                        item.id,
                        processing_run_id=run_id if existing_run is not None else None,
                        duration_ms=elapsed_ms,
                        error_message=str(exc),
                    )
                    uow.batch_jobs.refresh_job_progress(job_id)
                    uow.commit()

        with self._uow_factory() as uow:
            items = uow.batch_jobs.list_items(job_id)
            ok_count = sum(1 for i in items if i.status == BatchItemStatus.COMPLETED)
            fail_count = sum(1 for i in items if i.status == BatchItemStatus.FAILED)
            cancel_count = sum(1 for i in items if i.status == BatchItemStatus.CANCELLED)
            if cancelled or cancel_count > 0:
                final_status = BatchJobStatus.CANCELLED
            elif fail_count == 0 and ok_count == len(items):
                final_status = BatchJobStatus.COMPLETED
            elif ok_count > 0:
                final_status = BatchJobStatus.PARTIAL
            else:
                final_status = BatchJobStatus.FAILED
            final_job = uow.batch_jobs.refresh_job_progress(job_id, final_status=final_status)
            uow.commit()
            return final_job

    def cancel_job(self, job_id: UUID) -> bool:
        with self._uow_factory() as uow:
            updated = uow.batch_jobs.request_cancel(job_id)
            uow.commit()
            return updated

    def recover_interrupted(self, job_id: UUID) -> int:
        with self._uow_factory() as uow:
            count = uow.batch_jobs.mark_running_interrupted(job_id)
            uow.batch_jobs.refresh_job_progress(job_id)
            uow.commit()
            return count

    def resume_job(
        self,
        job_id: UUID,
        *,
        include_cancelled: bool = True,
        worker_id: str | None = None,
    ) -> BatchJob:
        statuses = [BatchItemStatus.INTERRUPTED, BatchItemStatus.PENDING]
        if include_cancelled:
            statuses.append(BatchItemStatus.CANCELLED)
        with self._uow_factory() as uow:
            uow.batch_jobs.mark_running_interrupted(job_id)
            uow.batch_jobs.reset_items_for_retry(job_id, statuses=tuple(statuses))
            uow.batch_jobs.refresh_job_progress(job_id)
            uow.commit()
        return self.run_job(job_id, worker_id=worker_id)

    def retry_failed(
        self,
        job_id: UUID,
        *,
        include_completed: bool = False,
        worker_id: str | None = None,
    ) -> BatchJob:
        with self._uow_factory() as uow:
            count = uow.batch_jobs.reset_items_for_retry(
                job_id,
                statuses=(
                    BatchItemStatus.FAILED,
                    BatchItemStatus.INTERRUPTED,
                    BatchItemStatus.CANCELLED,
                ),
                include_completed=include_completed,
            )
            uow.batch_jobs.refresh_job_progress(job_id)
            uow.commit()
        if count == 0:
            with self._uow_factory() as uow:
                existing = uow.batch_jobs.get_job(job_id)
                if existing is None:
                    raise PersistenceError(f"BatchJob not found: {job_id}")
                return existing
        return self.run_job(job_id, worker_id=worker_id)
