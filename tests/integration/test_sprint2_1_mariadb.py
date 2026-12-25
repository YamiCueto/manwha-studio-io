from __future__ import annotations

import hashlib
import os
import zipfile
from pathlib import Path
from uuid import uuid4

import pytest
from PIL import Image, ImageDraw
from sqlalchemy import text

from manhwa_ocr.application.use_cases import (
    BatchExecutionOptions,
    BatchProcessingUseCase,
    CatalogService,
    ExtractTextUseCase,
    HybridRunPersister,
    ImportChapterUseCase,
    SegmentPanelsUseCase,
)
from manhwa_ocr.domain.models import (
    BatchItemStatus,
    BatchJobStatus,
    BatchMode,
    EngineMetadata,
    ImportChapterRequest,
    InvalidImageError,
    PersistenceError,
    PreparedImage,
    RawTextDetection,
    RunKind,
    RunStatus,
    SupportedLanguage,
)
from manhwa_ocr.infrastructure.database import (
    ALLOWED_TEST_DB_NAME,
    DatabaseSettings,
    SqlAlchemyUnitOfWork,
    TestDatabaseSettings,
    create_database_engine,
    create_session_factory,
)
from manhwa_ocr.infrastructure.imaging import (
    AdaptiveImagePreprocessor,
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
from manhwa_ocr.infrastructure.segmentation import (
    DefaultPanelReadingOrderResolver,
    GeometricTextRegionAssociator,
    HeuristicDialogueCandidateDetector,
    OpenCvPanelDetector,
    PillowPanelImageExporter,
    PillowSegmentationAnnotator,
)


class _StubOcrEngine:
    def metadata(self, language: SupportedLanguage, device: str) -> EngineMetadata:
        return EngineMetadata(name="PaddleOCR", model="PP-OCRv5", device=device, language=language)

    def recognize(
        self,
        image: PreparedImage,
        language: SupportedLanguage,
        device: str,
    ) -> list[RawTextDetection]:
        return [
            RawTextDetection(
                text="Hola",
                confidence=0.95,
                polygon=[(20.0, 20.0), (120.0, 20.0), (120.0, 50.0), (20.0, 50.0)],
            )
        ]


def _make_panel_image(path: Path, color: tuple[int, int, int]) -> None:
    img = Image.new("RGB", (300, 380), color=(255, 255, 255))
    draw = ImageDraw.Draw(img)
    draw.rectangle([20, 20, 279, 170], fill=color, outline=(15, 15, 15), width=4)
    draw.rectangle([20, 205, 279, 359], fill=color, outline=(15, 15, 15), width=4)
    img.save(path, format="PNG")


@pytest.fixture(scope="module")
def s21_uow_factory():
    if not Path(".env.test").exists() and not os.environ.get("TEST_DB_PASSWORD"):
        pytest.skip("BLOCKED: manhwa_studio_test is not provisioned (.env.test missing).")
    settings = TestDatabaseSettings()
    assert settings.name == ALLOWED_TEST_DB_NAME
    app_settings = DatabaseSettings(
        _env_file=None,
        DB_HOST=settings.host,
        DB_PORT=settings.port,
        DB_NAME=settings.name,
        DB_USER=settings.user,
        DB_PASSWORD=settings.password,
    )
    engine = create_database_engine(app_settings)
    factory = create_session_factory(engine)
    with engine.connect() as conn:
        assert conn.execute(text("SELECT DATABASE()")).scalar_one() == ALLOWED_TEST_DB_NAME
    try:
        yield lambda: SqlAlchemyUnitOfWork(factory)
    finally:
        engine.dispose()


def _make_batch_uc(uow_factory, storage_root: Path):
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
        )

    return BatchProcessingUseCase(
        uow_factory=uow_factory,
        storage_root=storage_root,
        artifact_path_resolver=resolve_artifact_path,
        ocr_engine_factory=lambda _off: _StubOcrEngine(),
        extract_use_case_factory=_extract_factory,
        segment_use_case_factory=_segment_factory,
        lease_seconds=30,
        heartbeat_interval_seconds=10.0,
    )


def _setup_chapter_with_pages(uow_factory, tmp_path: Path, count: int = 3):
    storage_root = tmp_path / "storage"
    src_dir = tmp_path / "pages"
    src_dir.mkdir(exist_ok=True)
    for idx in range(1, count + 1):
        _make_panel_image(src_dir / f"{idx}.png", (70 + idx * 15, 110, 140))

    catalog = CatalogService(uow_factory, PillowImageReader())
    project = catalog.create_project(name="S21 Hardening", slug=f"s21-{uuid4().hex[:8]}")
    chapter = catalog.create_chapter(project_id=project.id, chapter_number="1")
    ImportChapterUseCase(
        uow_factory=uow_factory,
        image_reader=PillowImageReader(),
        zip_extractor=SafeZipArchiveExtractor(),
    ).execute(
        ImportChapterRequest(
            project_id=project.id,
            chapter_id=chapter.id,
            storage_root=storage_root,
            directory=src_dir,
        )
    )
    return project, chapter, storage_root, src_dir


def _expire_lease(uow_factory, job_id) -> None:
    with uow_factory() as uow:
        uow._session.execute(
            text("UPDATE batch_jobs SET lease_expires_at = '2020-01-01 00:00:00' WHERE id = :id"),
            {"id": str(job_id)},
        )
        uow.commit()


@pytest.mark.mariadb
def test_resume_and_retry_rejected_while_worker_active(s21_uow_factory, tmp_path: Path) -> None:
    project, chapter, storage_root, _ = _setup_chapter_with_pages(s21_uow_factory, tmp_path)
    uc = _make_batch_uc(s21_uow_factory, storage_root)
    job = uc.create_job(
        project_id=project.id,
        chapter_id=chapter.id,
        options=BatchExecutionOptions(mode=BatchMode.SEGMENT_ONLY),
    )

    with s21_uow_factory() as uow:
        gen = uow.batch_jobs.claim_job(job.id, "active-worker", lease_seconds=60)
        assert gen == 1
        uow.commit()

    with pytest.raises(PersistenceError, match="actively owned"):
        uc.resume_job(job.id, worker_id="intruder-resume")

    with pytest.raises(PersistenceError, match="actively owned"):
        uc.retry_failed(job.id, worker_id="intruder-retry")

    with pytest.raises(PersistenceError, match="actively owned"):
        uc.reconcile_orphaned_runs(job.id)

    with s21_uow_factory() as uow:
        assert uow.batch_jobs.get_job(job.id).owner_generation == 1
        assert uow.batch_jobs.get_job(job.id).lease_owner == "active-worker"


@pytest.mark.mariadb
def test_lease_expiration_recovery_and_stale_worker_fencing(
    s21_uow_factory, tmp_path: Path
) -> None:
    project, chapter, storage_root, _ = _setup_chapter_with_pages(s21_uow_factory, tmp_path)
    uc = _make_batch_uc(s21_uow_factory, storage_root)
    job = uc.create_job(
        project_id=project.id,
        chapter_id=chapter.id,
        options=BatchExecutionOptions(mode=BatchMode.SEGMENT_ONLY),
    )

    with s21_uow_factory() as uow:
        old_gen = uow.batch_jobs.claim_job(job.id, "stale-worker", lease_seconds=60)
        assert old_gen == 1
        stale_item = uow.batch_jobs.claim_next_item(job.id, "stale-worker", old_gen)
        assert stale_item is not None
        uow.commit()

    _expire_lease(s21_uow_factory, job.id)

    with s21_uow_factory() as uow:
        assert uow.batch_jobs.renew_lease(job.id, "stale-worker", old_gen) is False

    with s21_uow_factory() as uow:
        new_gen = uow.batch_jobs.claim_job(job.id, "new-worker", lease_seconds=60)
        assert new_gen == 2
        uow.commit()

    with (
        pytest.raises(PersistenceError, match="does not own|Stale owner"),
        s21_uow_factory() as uow,
    ):
        uow.batch_jobs.claim_next_item(job.id, "stale-worker", old_gen)

    with (
        pytest.raises(PersistenceError, match="does not own|Stale owner"),
        s21_uow_factory() as uow,
    ):
        uow.batch_jobs.attach_item_run(
            stale_item.id,
            processing_run_id=uuid4(),
            worker_id="stale-worker",
            owner_generation=old_gen,
        )

    with (
        pytest.raises(PersistenceError, match="does not own|Stale owner"),
        s21_uow_factory() as uow,
    ):
        uow.batch_jobs.mark_item_completed(
            stale_item.id,
            processing_run_id=uuid4(),
            duration_ms=10,
            worker_id="stale-worker",
            owner_generation=old_gen,
        )

    with (
        pytest.raises(PersistenceError, match="does not own|Stale owner"),
        s21_uow_factory() as uow,
    ):
        uow.batch_jobs.mark_item_failed(
            stale_item.id,
            processing_run_id=None,
            duration_ms=10,
            error_message="stale error",
            worker_id="stale-worker",
            owner_generation=old_gen,
        )

    with (
        pytest.raises(PersistenceError, match="does not own|Stale owner"),
        s21_uow_factory() as uow,
    ):
        uow.batch_jobs.refresh_job_progress(
            job.id,
            final_status=BatchJobStatus.FAILED,
            worker_id="stale-worker",
            owner_generation=old_gen,
        )

    _expire_lease(s21_uow_factory, job.id)
    finished = uc.resume_job(job.id, worker_id="recovery-worker")
    assert finished.status == BatchJobStatus.COMPLETED
    assert finished.owner_generation >= 3
    assert finished.succeeded_pages == 3


@pytest.mark.mariadb
def test_cancel_while_pending_is_preserved_on_claim(s21_uow_factory, tmp_path: Path) -> None:
    project, chapter, storage_root, _ = _setup_chapter_with_pages(
        s21_uow_factory, tmp_path, count=2
    )
    uc = _make_batch_uc(s21_uow_factory, storage_root)
    job = uc.create_job(
        project_id=project.id,
        chapter_id=chapter.id,
        options=BatchExecutionOptions(mode=BatchMode.SEGMENT_ONLY),
    )

    assert uc.cancel_job(job.id) is True
    finished = uc.run_job(job.id, worker_id="late-worker")
    assert finished.status == BatchJobStatus.CANCELLED
    assert finished.succeeded_pages == 0
    assert finished.cancel_requested is True
    with s21_uow_factory() as uow:
        items = uow.batch_jobs.list_items(job.id)
    assert all(i.status == BatchItemStatus.CANCELLED for i in items)
    assert all(i.attempts == 0 for i in items)


@pytest.mark.mariadb
def test_reconcile_orphaned_runs_covers_completed_running_and_unlinked(
    s21_uow_factory, tmp_path: Path
) -> None:
    project, chapter, storage_root, _ = _setup_chapter_with_pages(
        s21_uow_factory, tmp_path, count=3
    )
    uc = _make_batch_uc(s21_uow_factory, storage_root)
    persister = HybridRunPersister(s21_uow_factory)
    job = uc.create_job(
        project_id=project.id,
        chapter_id=chapter.id,
        options=BatchExecutionOptions(mode=BatchMode.SEGMENT_ONLY),
    )

    with s21_uow_factory() as uow:
        gen = uow.batch_jobs.claim_job(job.id, "crashed-worker", lease_seconds=60)
        assert gen is not None
        item1 = uow.batch_jobs.claim_next_item(job.id, "crashed-worker", gen)
        item2 = uow.batch_jobs.claim_next_item(job.id, "crashed-worker", gen)
        uow.batch_jobs.claim_next_item(job.id, "crashed-worker", gen)
        uow.commit()

    run_done = uuid4()
    persister.create_pending_run(
        run_id=run_done,
        source_image_id=item1.source_image_id,
        run_kind=RunKind.SEGMENTATION,
        config_json={},
    )
    with s21_uow_factory() as uow:
        uow.runs.update_status(run_done, RunStatus.COMPLETED)
        uow.batch_jobs.attach_item_run(
            item1.id, processing_run_id=run_done, worker_id="crashed-worker", owner_generation=gen
        )
        uow.commit()

    run_orphan = uuid4()
    persister.create_pending_run(
        run_id=run_orphan,
        source_image_id=item2.source_image_id,
        run_kind=RunKind.SEGMENTATION,
        config_json={},
    )
    persister.mark_running(run_orphan)
    with s21_uow_factory() as uow:
        uow.batch_jobs.attach_item_run(
            item2.id,
            processing_run_id=run_orphan,
            worker_id="crashed-worker",
            owner_generation=gen,
        )
        uow.commit()

    _expire_lease(s21_uow_factory, job.id)
    assert uc.reconcile_orphaned_runs(job.id) == 3

    with s21_uow_factory() as uow:
        items_by_page = {i.page_number: i for i in uow.batch_jobs.list_items(job.id)}
        assert items_by_page[1].status == BatchItemStatus.COMPLETED
        assert items_by_page[1].processing_run_id == run_done
        assert items_by_page[2].status == BatchItemStatus.INTERRUPTED
        assert items_by_page[3].status == BatchItemStatus.INTERRUPTED
        assert uow.runs.get_by_id(run_orphan).status == RunStatus.FAILED
        assert uow.batch_jobs.get_job(job.id).status == BatchJobStatus.INTERRUPTED

    resumed = uc.resume_job(job.id, worker_id="healer-worker")
    assert resumed.status == BatchJobStatus.COMPLETED
    with s21_uow_factory() as uow:
        final_items = {i.page_number: i for i in uow.batch_jobs.list_items(job.id)}
        assert final_items[1].processing_run_id == run_done
        assert final_items[1].attempts == 1
        assert final_items[2].attempts == 2
        assert final_items[3].attempts == 2


@pytest.mark.mariadb
def test_zip_import_rejects_duplicate_destinations(s21_uow_factory, tmp_path: Path) -> None:
    storage_root = tmp_path / "storage"
    catalog = CatalogService(s21_uow_factory, PillowImageReader())
    project = catalog.create_project(name="S21 Zip", slug=f"s21-zip-{uuid4().hex[:8]}")
    chapter = catalog.create_chapter(project_id=project.id, chapter_number="1")

    img_a = tmp_path / "a.png"
    _make_panel_image(img_a, (90, 90, 120))
    zip_path = tmp_path / "dup.zip"
    with zipfile.ZipFile(zip_path, "w") as zf:
        zf.write(img_a, arcname="1.png")
        zf.write(img_a, arcname="1.PNG")

    importer = ImportChapterUseCase(
        uow_factory=s21_uow_factory,
        image_reader=PillowImageReader(),
        zip_extractor=SafeZipArchiveExtractor(),
    )
    with pytest.raises(InvalidImageError, match="duplicate or case-colliding"):
        importer.execute(
            ImportChapterRequest(
                project_id=project.id,
                chapter_id=chapter.id,
                storage_root=storage_root,
                zip_path=zip_path,
            )
        )


@pytest.mark.mariadb
def test_import_repairs_legacy_sprint1_1_source_images(s21_uow_factory, tmp_path: Path) -> None:
    storage_root = tmp_path / "storage"
    img_null = tmp_path / "legacy_null.png"
    img_missing = tmp_path / "legacy_missing.png"
    _make_panel_image(img_null, (80, 120, 160))
    _make_panel_image(img_missing, (160, 120, 80))
    hash_null = hashlib.sha256(img_null.read_bytes()).hexdigest()
    hash_missing = hashlib.sha256(img_missing.read_bytes()).hexdigest()

    catalog = CatalogService(s21_uow_factory, PillowImageReader())
    project = catalog.create_project(name="S21 Legacy", slug=f"s21-leg-{uuid4().hex[:8]}")
    chapter = catalog.create_chapter(project_id=project.id, chapter_number="1")

    rec_null = catalog.register_image(
        chapter_id=chapter.id, image_path=img_null, relative_path=None
    )
    rec_missing = catalog.register_image(
        chapter_id=chapter.id,
        image_path=img_missing,
        relative_path="projects/nonexistent/original.png",
    )

    importer = ImportChapterUseCase(
        uow_factory=s21_uow_factory,
        image_reader=PillowImageReader(),
        zip_extractor=SafeZipArchiveExtractor(),
    )
    result = importer.execute(
        ImportChapterRequest(
            project_id=project.id,
            chapter_id=chapter.id,
            storage_root=storage_root,
            files=(img_null, img_missing),
        )
    )
    assert result.pages_imported == 2

    with s21_uow_factory() as uow:
        repaired_null = uow.source_images.get_by_id(rec_null.id)
        repaired_missing = uow.source_images.get_by_id(rec_missing.id)

    assert repaired_null is not None and repaired_null.relative_path is not None
    assert repaired_missing is not None and repaired_missing.relative_path is not None

    copied_null = resolve_artifact_path(storage_root, repaired_null.relative_path)
    copied_missing = resolve_artifact_path(storage_root, repaired_missing.relative_path)
    assert hashlib.sha256(copied_null.read_bytes()).hexdigest() == hash_null
    assert hashlib.sha256(copied_missing.read_bytes()).hexdigest() == hash_missing
    assert hashlib.sha256(img_null.read_bytes()).hexdigest() == hash_null
    assert hashlib.sha256(img_missing.read_bytes()).hexdigest() == hash_missing
