from __future__ import annotations

import argparse
import signal
import sys
import threading
from pathlib import Path
from uuid import UUID

from manhwa_ocr.application.use_cases import (
    BatchProcessingUseCase,
    ExtractTextUseCase,
    SegmentPanelsUseCase,
)
from manhwa_ocr.application.use_cases.batch_processing import (
    WorkerOwnershipLostError,
    default_worker_id,
)
from manhwa_ocr.domain.models import BatchJobStatus, PersistenceError
from manhwa_ocr.infrastructure.database import (
    DatabaseSettings,
    SqlAlchemyUnitOfWork,
    StorageSettings,
    create_database_engine,
    create_session_factory,
)
from manhwa_ocr.infrastructure.imaging import (
    AdaptiveImagePreprocessor,
    MemorySampler,
    PillowImageAnnotator,
    PillowImageReader,
    TopToBottomLeftToRightResolver,
)
from manhwa_ocr.infrastructure.persistence import (
    JsonOcrResultRepository,
    JsonSegmentationResultRepository,
    resolve_artifact_path,
)


def _build_batch_use_case(
    uow_factory,
    storage_root: Path,
    *,
    lease_seconds: int = 60,
    heartbeat_interval_seconds: float = 15.0,
) -> BatchProcessingUseCase:
    from manhwa_ocr.infrastructure.segmentation import (
        DefaultPanelReadingOrderResolver,
        GeometricTextRegionAssociator,
        HeuristicDialogueCandidateDetector,
        OpenCvPanelDetector,
        PillowPanelImageExporter,
        PillowSegmentationAnnotator,
    )

    def _ocr_factory(offline: bool):
        from manhwa_ocr.infrastructure.ocr import PaddleOcrEngine

        return PaddleOcrEngine(offline=offline)

    def _extract_factory(engine):
        return ExtractTextUseCase(
            image_reader=PillowImageReader(),
            preprocessor=AdaptiveImagePreprocessor(),
            ocr_engine=engine,
            reading_order_resolver=TopToBottomLeftToRightResolver(),
            result_repository=JsonOcrResultRepository(),
            image_annotator=PillowImageAnnotator(),
        )

    def _segment_factory(get_engine):
        return SegmentPanelsUseCase(
            image_reader=PillowImageReader(),
            panel_detector=OpenCvPanelDetector(),
            panel_reading_order_resolver=DefaultPanelReadingOrderResolver(),
            dialogue_detector=HeuristicDialogueCandidateDetector(),
            text_associator=GeometricTextRegionAssociator(),
            panel_exporter=PillowPanelImageExporter(),
            result_repository=JsonSegmentationResultRepository(),
            annotator=PillowSegmentationAnnotator(),
            image_preprocessor=AdaptiveImagePreprocessor(),
            text_reading_order_resolver=TopToBottomLeftToRightResolver(),
            ocr_engine_factory=get_engine,
            memory_sampler_factory=MemorySampler,
        )

    return BatchProcessingUseCase(
        uow_factory=uow_factory,
        storage_root=storage_root,
        artifact_path_resolver=resolve_artifact_path,
        ocr_engine_factory=_ocr_factory,
        extract_use_case_factory=_extract_factory,
        segment_use_case_factory=_segment_factory,
        lease_seconds=lease_seconds,
        heartbeat_interval_seconds=heartbeat_interval_seconds,
    )


def run_worker_loop(
    *,
    uow_factory,
    storage_root: Path,
    worker_id: str | None = None,
    poll_interval_seconds: float = 1.0,
    lease_seconds: int = 60,
    heartbeat_interval_seconds: float = 15.0,
    once: bool = False,
    stop_event: threading.Event | None = None,
    target_job_id: UUID | None = None,
) -> int:
    active_worker = worker_id or default_worker_id()
    stopper = stop_event or threading.Event()
    batch_uc = _build_batch_use_case(
        uow_factory,
        storage_root,
        lease_seconds=lease_seconds,
        heartbeat_interval_seconds=heartbeat_interval_seconds,
    )
    processed_jobs = 0

    while not stopper.is_set():
        with uow_factory() as uow:
            next_job_id = (
                target_job_id
                if target_job_id is not None
                else uow.batch_jobs.find_next_claimable_job_id()
            )
            next_job = uow.batch_jobs.get_job(next_job_id) if next_job_id is not None else None
        if next_job_id is None or next_job is None:
            if once:
                break
            stopper.wait(poll_interval_seconds)
            continue

        if next_job.status in {BatchJobStatus.RUNNING, BatchJobStatus.INTERRUPTED}:
            try:
                batch_uc.reconcile_orphaned_runs(next_job_id)
            except PersistenceError:
                if once:
                    break
                stopper.wait(poll_interval_seconds)
                continue

        try:
            finished = batch_uc.run_job(next_job_id, worker_id=active_worker)
            processed_jobs += 1
            print(
                f"[worker:{active_worker}] job={finished.id} status={finished.status.value} "
                f"{finished.processed_pages}/{finished.total_pages}",
                flush=True,
            )
        except (WorkerOwnershipLostError, PersistenceError) as exc:
            print(f"[worker:{active_worker}] skipped job={next_job_id}: {exc}", flush=True)
        if once:
            break

    return processed_jobs


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="manhwa_worker",
        description="Independent local worker consuming MariaDB batch_jobs queue.",
    )
    parser.add_argument("--worker-id", default=None)
    parser.add_argument("--poll-interval", type=float, default=1.0)
    parser.add_argument("--lease-seconds", type=int, default=60)
    parser.add_argument("--heartbeat-interval", type=float, default=15.0)
    parser.add_argument("--once", action="store_true")
    args = parser.parse_args(argv)

    stop_event = threading.Event()

    def _handle_signal(_signum, _frame) -> None:
        stop_event.set()

    signal.signal(signal.SIGINT, _handle_signal)
    if hasattr(signal, "SIGTERM"):
        signal.signal(signal.SIGTERM, _handle_signal)

    settings = DatabaseSettings()
    storage_root = StorageSettings().resolved_root()
    engine = create_database_engine(settings)
    session_factory = create_session_factory(engine)
    active_worker = args.worker_id or default_worker_id()
    print(f"[worker:{active_worker}] started (poll={args.poll_interval}s)", flush=True)
    try:
        run_worker_loop(
            uow_factory=lambda: SqlAlchemyUnitOfWork(session_factory),
            storage_root=storage_root,
            worker_id=active_worker,
            poll_interval_seconds=args.poll_interval,
            lease_seconds=args.lease_seconds,
            heartbeat_interval_seconds=args.heartbeat_interval,
            once=bool(args.once),
            stop_event=stop_event,
        )
    finally:
        engine.dispose()
        print(f"[worker:{active_worker}] stopped", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
