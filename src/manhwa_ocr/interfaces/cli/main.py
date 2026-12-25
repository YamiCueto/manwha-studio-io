from __future__ import annotations

import argparse
import sys
from pathlib import Path
from uuid import UUID, uuid4

from manhwa_ocr.application.use_cases import (
    BatchExecutionOptions,
    BatchProcessingUseCase,
    CatalogService,
    ExportChapterUseCase,
    ExtractTextUseCase,
    HybridRunPersister,
    ImportChapterUseCase,
    SegmentPanelsUseCase,
)
from manhwa_ocr.domain.models import (
    BatchJobStatus,
    BatchMode,
    ExtractionRequest,
    ImportChapterRequest,
    InvalidImageError,
    ManhwaOcrError,
    OcrInferenceError,
    PersistenceError,
    ReadingDirection,
    RunKind,
    SegmentationRequest,
    SupportedLanguage,
    UnsupportedLanguageError,
)
from manhwa_ocr.infrastructure.imaging import (
    AdaptiveImagePreprocessor,
    MemorySampler,
    PillowImageAnnotator,
    PillowImageReader,
    SafeZipArchiveExtractor,
    TopToBottomLeftToRightResolver,
)
from manhwa_ocr.infrastructure.persistence import (
    JsonOcrResultRepository,
    JsonSegmentationResultRepository,
    resolve_artifact_path,
)


def _confidence_value(raw: str) -> float:
    try:
        value = float(raw)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("min-confidence must be a number.") from exc
    if not 0.0 <= value <= 1.0:
        raise argparse.ArgumentTypeError("min-confidence must be between 0.0 and 1.0.")
    return value


def _add_db_persistence_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--persist-db", action="store_true")
    parser.add_argument("--project-id", type=str, default=None)
    parser.add_argument("--chapter-id", type=str, default=None)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="manhwa_ocr",
        description="Local OCR, panel segmentation, and chapter batch CLI for manga and manhwa.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    extract = subparsers.add_parser("extract", help="Extract text regions from a single image.")
    extract.add_argument("--input", required=True, type=Path)
    extract.add_argument(
        "--lang", required=True, choices=[lang.value for lang in SupportedLanguage]
    )
    extract.add_argument("--output", required=True, type=Path)
    extract.add_argument("--min-confidence", type=_confidence_value, default=0.80)
    extract.add_argument("--device", choices=["cpu"], default="cpu")
    extract.add_argument("--max-side", type=int, default=None)
    extract.add_argument("--offline", action="store_true")
    _add_db_persistence_args(extract)

    segment = subparsers.add_parser(
        "segment", help="Segment panels and optionally run OCR on a single image."
    )
    segment.add_argument("--input", required=True, type=Path)
    segment.add_argument("--output", required=True, type=Path)
    segment.add_argument(
        "--reading-order",
        choices=[d.value for d in ReadingDirection],
        default=ReadingDirection.LTR.value,
    )
    segment.add_argument("--detect-dialogue", action="store_true")
    segment.add_argument("--ocr", action="store_true")
    segment.add_argument("--lang", choices=[lang.value for lang in SupportedLanguage], default=None)
    segment.add_argument("--offline", action="store_true")
    segment.add_argument("--min-confidence", type=_confidence_value, default=0.80)
    _add_db_persistence_args(segment)

    project = subparsers.add_parser("project", help="Manage projects in MariaDB catalog.")
    project_sub = project.add_subparsers(dest="project_command", required=True)
    p_create = project_sub.add_parser("create", help="Create a project.")
    p_create.add_argument("--name", required=True)
    p_create.add_argument("--slug", required=True)
    p_create.add_argument("--description", default=None)
    project_sub.add_parser("list", help="List projects.")

    chapter = subparsers.add_parser("chapter", help="Manage and process chapters.")
    chapter_sub = chapter.add_subparsers(dest="chapter_command", required=True)
    c_create = chapter_sub.add_parser("create", help="Create a chapter.")
    c_create.add_argument("--project-id", required=True)
    c_create.add_argument("--number", required=True)
    c_create.add_argument("--title", default=None)
    c_list = chapter_sub.add_parser("list", help="List chapters for a project.")
    c_list.add_argument("--project-id", required=True)

    c_import = chapter_sub.add_parser("import", help="Import chapter pages locally.")
    c_import.add_argument("--project-id", required=True)
    c_import.add_argument("--chapter-id", required=True)
    import_src = c_import.add_mutually_exclusive_group(required=True)
    import_src.add_argument("--dir", type=Path, default=None)
    import_src.add_argument("--zip", type=Path, default=None)
    import_src.add_argument("--files", nargs="+", type=Path, default=None)

    c_pages = chapter_sub.add_parser("pages", help="List imported pages in reading order.")
    c_pages.add_argument("--chapter-id", required=True)

    c_status = chapter_sub.add_parser("status", help="Show chapter pages and jobs status.")
    c_status.add_argument("--chapter-id", required=True)

    c_process = chapter_sub.add_parser("process", help="Create and run a batch processing job.")
    c_process.add_argument("--project-id", required=True)
    c_process.add_argument("--chapter-id", required=True)
    c_process.add_argument("--mode", required=True, choices=[m.value for m in BatchMode])
    c_process.add_argument(
        "--lang", choices=[lang.value for lang in SupportedLanguage], default=None
    )
    c_process.add_argument(
        "--reading-order",
        choices=[d.value for d in ReadingDirection],
        default=ReadingDirection.LTR.value,
    )
    c_process.add_argument("--min-confidence", type=_confidence_value, default=0.80)
    c_process.add_argument("--offline", action="store_true")
    c_process.add_argument("--enqueue-only", action="store_true")

    c_export = chapter_sub.add_parser("export", help="Export versioned chapter manifest JSON.")
    c_export.add_argument("--chapter-id", required=True)
    c_export.add_argument("--job-id", default=None)
    c_export.add_argument("--output", type=Path, default=None)

    image = subparsers.add_parser("image", help="Manage source images in MariaDB catalog.")
    image_sub = image.add_subparsers(dest="image_command", required=True)
    i_reg = image_sub.add_parser("register", help="Register a source image.")
    i_reg.add_argument("--chapter-id", required=True)
    i_reg.add_argument("--input", required=True, type=Path)
    i_reg.add_argument("--relative-path", default=None)

    runs = subparsers.add_parser("runs", help="Query processing run history in MariaDB.")
    runs_sub = runs.add_subparsers(dest="runs_command", required=True)
    r_list = runs_sub.add_parser("list", help="List runs for a source image.")
    r_list.add_argument("--image-id", required=True)

    job = subparsers.add_parser("job", help="Inspect and control persistent batch jobs.")
    job_sub = job.add_subparsers(dest="job_command", required=True)
    j_list = job_sub.add_parser("list", help="List batch jobs.")
    j_list.add_argument("--chapter-id", default=None)
    j_list.add_argument("--status", choices=[s.value for s in BatchJobStatus], default=None)
    j_status = job_sub.add_parser("status", help="Show job progress and per-page items.")
    j_status.add_argument("--job-id", required=True)
    j_cancel = job_sub.add_parser("cancel", help="Request cooperative cancellation.")
    j_cancel.add_argument("--job-id", required=True)
    j_resume = job_sub.add_parser("resume", help="Resume an interrupted or cancelled job.")
    j_resume.add_argument("--job-id", required=True)
    j_retry = job_sub.add_parser("retry", help="Retry failed items in a job.")
    j_retry.add_argument("--job-id", required=True)
    j_retry.add_argument("--include-completed", action="store_true")
    j_reconcile = job_sub.add_parser(
        "reconcile", help="Reconcile orphaned processing runs for a job with an expired lease."
    )
    j_reconcile.add_argument("--job-id", required=True)
    return parser


def _build_storage_root() -> Path:
    from manhwa_ocr.infrastructure.database import StorageSettings

    return StorageSettings().resolved_root()


def _build_db_uow_factory():
    from manhwa_ocr.infrastructure.database import (
        DatabaseSettings,
        SqlAlchemyUnitOfWork,
        create_database_engine,
        create_session_factory,
    )

    settings = DatabaseSettings()
    engine = create_database_engine(settings)
    session_factory = create_session_factory(engine)
    return lambda: SqlAlchemyUnitOfWork(session_factory)


def _build_extract_use_case(*, max_side: int | None, offline: bool) -> ExtractTextUseCase:
    from manhwa_ocr.infrastructure.ocr import PaddleOcrEngine

    return ExtractTextUseCase(
        image_reader=PillowImageReader(),
        preprocessor=AdaptiveImagePreprocessor(max_side=max_side),
        ocr_engine=PaddleOcrEngine(offline=offline),
        reading_order_resolver=TopToBottomLeftToRightResolver(),
        result_repository=JsonOcrResultRepository(),
        image_annotator=PillowImageAnnotator(),
    )


def _build_segment_use_case(*, offline: bool) -> SegmentPanelsUseCase:
    from manhwa_ocr.infrastructure.segmentation import (
        DefaultPanelReadingOrderResolver,
        GeometricTextRegionAssociator,
        HeuristicDialogueCandidateDetector,
        OpenCvPanelDetector,
        PillowPanelImageExporter,
        PillowSegmentationAnnotator,
    )

    def _create_ocr_engine():
        from manhwa_ocr.infrastructure.ocr import PaddleOcrEngine

        return PaddleOcrEngine(offline=offline)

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
        ocr_engine_factory=_create_ocr_engine,
        memory_sampler_factory=MemorySampler,
    )


def _build_batch_use_case(uow_factory, storage_root: Path) -> BatchProcessingUseCase:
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
    )


def _validate_db_args(args: argparse.Namespace) -> tuple[UUID, UUID] | None:
    if not args.persist_db:
        if args.project_id is not None or args.chapter_id is not None:
            raise ValueError("--project-id and --chapter-id require --persist-db.")
        return None
    if not args.project_id or not args.chapter_id:
        raise ValueError("--project-id and --chapter-id are required with --persist-db.")
    return UUID(args.project_id), UUID(args.chapter_id)


def _handle_extract(args: argparse.Namespace) -> int:
    db_ids = _validate_db_args(args)
    run_id = str(uuid4())
    output_root = args.output
    persister: HybridRunPersister | None = None
    storage_root: Path | None = None

    if db_ids is not None:
        project_id, chapter_id = db_ids
        storage_root = _build_storage_root()
        uow_factory = _build_db_uow_factory()
        catalog = CatalogService(uow_factory, PillowImageReader())
        catalog.validate_project_chapter(project_id, chapter_id)
        source_image = catalog.register_image(chapter_id=chapter_id, image_path=args.input)
        output_root = (
            storage_root
            / "projects"
            / str(project_id)
            / "chapters"
            / str(chapter_id)
            / "images"
            / str(source_image.id)
        )
        persister = HybridRunPersister(uow_factory)
        persister.create_pending_run(
            run_id=UUID(run_id),
            source_image_id=source_image.id,
            run_kind=RunKind.OCR,
            config_json={
                "lang": args.lang,
                "min_confidence": args.min_confidence,
                "device": args.device,
                "max_side": args.max_side,
                "offline": bool(args.offline),
            },
        )
        persister.mark_running(UUID(run_id))

    try:
        request = ExtractionRequest(
            input_path=args.input,
            output_dir=output_root,
            language=SupportedLanguage(args.lang),
            min_confidence=args.min_confidence,
            device=args.device,
            run_id=run_id,
        )
        use_case = _build_extract_use_case(max_side=args.max_side, offline=args.offline)
        artifacts = use_case.execute(request)
        if persister is not None and storage_root is not None:
            persister.complete_ocr_run(artifacts=artifacts, storage_root=storage_root)
    except Exception as exc:
        if persister is not None:
            persister.mark_failed(UUID(run_id), str(exc))
        raise

    review_count = sum(1 for region in artifacts.result.regions if region.requires_review)
    print(f"Run ID: {artifacts.run_id}")
    print(f"JSON: {artifacts.json_path}")
    print(f"Annotated: {artifacts.annotated_image_path}")
    print(
        f"Regions: {artifacts.result.metrics.regions_detected} "
        f"(requires_review: {review_count}) | "
        f"Time: {artifacts.result.metrics.processing_time_ms} ms"
    )
    return 0


def _handle_segment(args: argparse.Namespace) -> int:
    if args.ocr and args.lang is None:
        print("Error (arguments): --lang is required when --ocr is enabled.", file=sys.stderr)
        return 2
    if not args.ocr and args.lang is not None:
        print("Error (arguments): --lang cannot be used without --ocr.", file=sys.stderr)
        return 2

    db_ids = _validate_db_args(args)
    run_id = str(uuid4())
    output_root = args.output
    persister: HybridRunPersister | None = None
    storage_root: Path | None = None

    if db_ids is not None:
        project_id, chapter_id = db_ids
        storage_root = _build_storage_root()
        uow_factory = _build_db_uow_factory()
        catalog = CatalogService(uow_factory, PillowImageReader())
        catalog.validate_project_chapter(project_id, chapter_id)
        source_image = catalog.register_image(chapter_id=chapter_id, image_path=args.input)
        output_root = (
            storage_root
            / "projects"
            / str(project_id)
            / "chapters"
            / str(chapter_id)
            / "images"
            / str(source_image.id)
        )
        persister = HybridRunPersister(uow_factory)
        persister.create_pending_run(
            run_id=UUID(run_id),
            source_image_id=source_image.id,
            run_kind=RunKind.SEGMENTATION,
            config_json={
                "reading_order": args.reading_order,
                "detect_dialogue": bool(args.detect_dialogue),
                "ocr": bool(args.ocr),
                "lang": args.lang,
                "offline": bool(args.offline),
                "min_confidence": args.min_confidence,
            },
        )
        persister.mark_running(UUID(run_id))

    try:
        request = SegmentationRequest(
            input_path=args.input,
            output_dir=output_root,
            reading_order=ReadingDirection(args.reading_order),
            detect_dialogue=bool(args.detect_dialogue),
            run_ocr=bool(args.ocr),
            language=SupportedLanguage(args.lang) if args.lang is not None else None,
            offline=bool(args.offline),
            min_confidence=args.min_confidence,
            run_id=run_id,
        )
        use_case = _build_segment_use_case(offline=request.offline)
        artifacts = use_case.execute(request)
        if persister is not None and storage_root is not None:
            persister.complete_segmentation_run(artifacts=artifacts, storage_root=storage_root)
    except Exception as exc:
        if persister is not None:
            persister.mark_failed(UUID(run_id), str(exc))
        raise

    metrics = artifacts.result.metrics
    rss_label = f"{metrics.peak_rss_mb:.2f} MB" if metrics.peak_rss_mb is not None else "n/a"
    print(f"Run ID: {artifacts.run_id}")
    print(f"Manifest: {artifacts.manifest_path}")
    print(f"Annotated: {artifacts.annotated_image_path}")
    print(
        f"Panels: {metrics.panels_detected} (review: {metrics.panels_requiring_review}) | "
        f"Dialogue: {metrics.dialogue_candidates_detected} | "
        f"Text: {metrics.text_regions_detected} "
        f"(assigned: {metrics.text_regions_assigned}, "
        f"ambiguous: {metrics.text_regions_ambiguous}, "
        f"unassigned: {metrics.text_regions_unassigned}) | "
        f"Time: {metrics.processing_time_ms} ms | "
        f"Py tracked: {metrics.peak_memory_mb:.2f} MB | "
        f"Peak RSS (sampled): {rss_label}"
    )
    return 0


def _print_job_summary(job) -> None:
    print(
        f"{job.id} | {job.mode.value} | {job.status.value} | "
        f"{job.processed_pages}/{job.total_pages} "
        f"(ok={job.succeeded_pages}, fail={job.failed_pages}) | "
        f"duration={job.duration_ms or 0}ms"
    )


def _handle_catalog(args: argparse.Namespace) -> int:
    uow_factory = _build_db_uow_factory()
    catalog = CatalogService(uow_factory, PillowImageReader())
    if args.command == "project":
        if args.project_command == "create":
            project = catalog.create_project(
                name=args.name, slug=args.slug, description=args.description
            )
            print(f"{project.id} | {project.slug} | {project.name}")
            return 0
        for project in catalog.list_projects():
            print(f"{project.id} | {project.slug} | {project.name}")
        return 0
    if args.command == "chapter":
        if args.chapter_command == "create":
            chapter = catalog.create_chapter(
                project_id=UUID(args.project_id),
                chapter_number=args.number,
                title=args.title,
            )
            print(f"{chapter.id} | {chapter.chapter_number} | {chapter.title or ''}")
            return 0
        if args.chapter_command == "list":
            for chapter in catalog.list_chapters(UUID(args.project_id)):
                print(f"{chapter.id} | {chapter.chapter_number} | {chapter.title or ''}")
            return 0
        if args.chapter_command == "import":
            storage_root = _build_storage_root()
            importer = ImportChapterUseCase(
                uow_factory=uow_factory,
                image_reader=PillowImageReader(),
                zip_extractor=SafeZipArchiveExtractor(),
            )
            result = importer.execute(
                ImportChapterRequest(
                    project_id=UUID(args.project_id),
                    chapter_id=UUID(args.chapter_id),
                    storage_root=storage_root,
                    directory=args.dir,
                    zip_path=args.zip,
                    files=tuple(args.files or ()),
                )
            )
            print(
                f"Imported: {result.pages_imported} | Skipped: {result.pages_skipped_existing} | "
                f"Duplicates: {result.duplicates_detected} | Total pages: {result.pages_total}"
            )
            return 0
        if args.chapter_command == "pages":
            with uow_factory() as uow:
                pages = uow.chapter_pages.list_by_chapter(UUID(args.chapter_id))
            for page in pages:
                dup = " dup" if page.is_duplicate else ""
                print(
                    f"#{page.page_number:03d} | {page.original_filename} | "
                    f"img={page.source_image_id}{dup}"
                )
            return 0
        if args.chapter_command == "status":
            with uow_factory() as uow:
                pages = uow.chapter_pages.list_by_chapter(UUID(args.chapter_id))
                jobs = uow.batch_jobs.list_jobs(chapter_id=UUID(args.chapter_id))
            print(f"Pages: {len(pages)} | Jobs: {len(jobs)}")
            for job in jobs:
                _print_job_summary(job)
            return 0
        if args.chapter_command == "process":
            storage_root = _build_storage_root()
            batch_uc = _build_batch_use_case(uow_factory, storage_root)
            options = BatchExecutionOptions(
                mode=BatchMode(args.mode),
                language=SupportedLanguage(args.lang) if args.lang else None,
                reading_order=ReadingDirection(args.reading_order),
                min_confidence=args.min_confidence,
                offline=bool(args.offline),
            )
            job = batch_uc.create_job(
                project_id=UUID(args.project_id),
                chapter_id=UUID(args.chapter_id),
                options=options,
            )
            if args.enqueue_only:
                _print_job_summary(job)
                return 0
            finished = batch_uc.run_job(job.id)
            _print_job_summary(finished)
            return (
                0 if finished.status in {BatchJobStatus.COMPLETED, BatchJobStatus.CANCELLED} else 1
            )
        if args.chapter_command == "export":
            storage_root = _build_storage_root()
            exporter = ExportChapterUseCase(uow_factory=uow_factory, storage_root=storage_root)
            target = exporter.execute(
                chapter_id=UUID(args.chapter_id),
                job_id=UUID(args.job_id) if args.job_id else None,
                output_path=args.output,
            )
            print(f"Exported: {target}")
            return 0
    if args.command == "image" and args.image_command == "register":
        img = catalog.register_image(
            chapter_id=UUID(args.chapter_id),
            image_path=args.input,
            relative_path=args.relative_path,
        )
        print(f"{img.id} | {img.filename} | {img.width}x{img.height} | {img.sha256[:12]}")
        return 0
    if args.command == "runs" and args.runs_command == "list":
        for run in catalog.list_runs_for_image(UUID(args.image_id)):
            print(f"{run.id} | {run.run_kind.value} | {run.status.value} | {run.created_at}")
        return 0
    if args.command == "job":
        if args.job_command == "list":
            with uow_factory() as uow:
                jobs = uow.batch_jobs.list_jobs(
                    chapter_id=UUID(args.chapter_id) if args.chapter_id else None,
                    status=BatchJobStatus(args.status) if args.status else None,
                )
            for job in jobs:
                _print_job_summary(job)
            return 0
        if args.job_command == "status":
            with uow_factory() as uow:
                job = uow.batch_jobs.get_job(UUID(args.job_id))
                if job is None:
                    raise PersistenceError(f"BatchJob not found: {args.job_id}")
                items = uow.batch_jobs.list_items(job.id)
            _print_job_summary(job)
            for item in items:
                print(
                    f"  page={item.page_number:03d} | {item.status.value} | "
                    f"attempts={item.attempts} | run={item.processing_run_id or '-'} | "
                    f"err={item.error_message or '-'}"
                )
            return 0
        storage_root = _build_storage_root()
        batch_uc = _build_batch_use_case(uow_factory, storage_root)
        if args.job_command == "cancel":
            ok = batch_uc.cancel_job(UUID(args.job_id))
            print(f"Cancel requested: {ok}")
            return 0
        if args.job_command == "resume":
            finished = batch_uc.resume_job(UUID(args.job_id))
            _print_job_summary(finished)
            return 0
        if args.job_command == "retry":
            finished = batch_uc.retry_failed(
                UUID(args.job_id), include_completed=bool(args.include_completed)
            )
            _print_job_summary(finished)
            return 0
        if args.job_command == "reconcile":
            reconciled = batch_uc.reconcile_orphaned_runs(UUID(args.job_id))
            print(f"Reconciled items: {reconciled}")
            return 0
    return 2


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        if args.command == "extract":
            return _handle_extract(args)
        if args.command == "segment":
            return _handle_segment(args)
        if args.command in {"project", "chapter", "image", "runs", "job"}:
            return _handle_catalog(args)
        parser.error(f"Unknown command: {args.command}")
    except InvalidImageError as exc:
        print(f"Error (input): {exc}", file=sys.stderr)
        return 2
    except UnsupportedLanguageError as exc:
        print(f"Error (language): {exc}", file=sys.stderr)
        return 3
    except OcrInferenceError as exc:
        print(f"Error (ocr): {exc}", file=sys.stderr)
        return 4
    except PersistenceError as exc:
        print(f"Error (output): {exc}", file=sys.stderr)
        return 5
    except (ManhwaOcrError, ValueError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2
    return 1
