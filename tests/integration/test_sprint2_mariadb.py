from __future__ import annotations

import hashlib
import json
import os
import threading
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
    ExportChapterUseCase,
    ExtractTextUseCase,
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


class _CountingStubOcrEngine:
    init_count = 0

    def __init__(self, fail_on_call: set[int] | None = None) -> None:
        _CountingStubOcrEngine.init_count += 1
        self._call = 0
        self._fail_on_call = fail_on_call or set()

    def metadata(self, language: SupportedLanguage, device: str) -> EngineMetadata:
        return EngineMetadata(name="PaddleOCR", model="PP-OCRv5", device=device, language=language)

    def recognize(
        self,
        image: PreparedImage,
        language: SupportedLanguage,
        device: str,
    ) -> list[RawTextDetection]:
        self._call += 1
        if self._call in self._fail_on_call:
            raise RuntimeError(f"Simulated page OCR error on call {self._call}")
        return [
            RawTextDetection(
                text=f"Linea {self._call}",
                confidence=0.96,
                polygon=[(40.0, 50.0), (180.0, 50.0), (180.0, 85.0), (40.0, 85.0)],
            )
        ]


def _make_panel_image(path: Path, seed_color: tuple[int, int, int]) -> None:
    img = Image.new("RGB", (360, 460), color=(255, 255, 255))
    draw = ImageDraw.Draw(img)
    draw.rectangle([25, 25, 334, 210], fill=seed_color, outline=(20, 20, 20), width=4)
    draw.rectangle([25, 245, 334, 434], fill=seed_color, outline=(20, 20, 20), width=4)
    img.save(path, format="PNG")


@pytest.fixture(scope="module")
def s2_uow_factory():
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


def _make_batch_uc(uow_factory, storage_root: Path, ocr_factory):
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
        ocr_engine_factory=ocr_factory,
        extract_use_case_factory=_extract_factory,
        segment_use_case_factory=_segment_factory,
    )


@pytest.mark.mariadb
def test_chapter_import_natural_order_duplicates_idempotency_and_corrupt(
    s2_uow_factory, tmp_path: Path
) -> None:
    storage_root = tmp_path / "storage"
    src_dir = tmp_path / "src_pages"
    src_dir.mkdir()
    _make_panel_image(src_dir / "1.png", (100, 120, 150))
    _make_panel_image(src_dir / "2.png", (100, 120, 150))
    _make_panel_image(src_dir / "10.png", (120, 100, 140))
    orig_hashes = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in src_dir.iterdir()}

    catalog = CatalogService(s2_uow_factory, PillowImageReader())
    project = catalog.create_project(name="S2 Import", slug=f"s2-imp-{uuid4().hex[:8]}")
    chapter = catalog.create_chapter(project_id=project.id, chapter_number="1")

    importer = ImportChapterUseCase(
        uow_factory=s2_uow_factory,
        image_reader=PillowImageReader(),
        zip_extractor=SafeZipArchiveExtractor(),
    )
    first = importer.execute(
        ImportChapterRequest(
            project_id=project.id,
            chapter_id=chapter.id,
            storage_root=storage_root,
            directory=src_dir,
        )
    )
    assert first.pages_imported == 3
    assert first.duplicates_detected == 1
    assert [p.original_filename for p in first.pages] == ["1.png", "2.png", "10.png"]
    assert first.pages[0].source_image_id == first.pages[1].source_image_id
    assert first.pages[1].is_duplicate is True
    assert first.pages[2].is_duplicate is False

    second = importer.execute(
        ImportChapterRequest(
            project_id=project.id,
            chapter_id=chapter.id,
            storage_root=storage_root,
            directory=src_dir,
        )
    )
    assert second.pages_imported == 0
    assert second.pages_skipped_existing == 3
    assert second.pages_total == 3

    for p in src_dir.iterdir():
        assert hashlib.sha256(p.read_bytes()).hexdigest() == orig_hashes[p.name]

    bad_dir = tmp_path / "bad_pages"
    bad_dir.mkdir()
    (bad_dir / "1.png").write_bytes(b"corrupt")
    with pytest.raises(InvalidImageError):
        importer.execute(
            ImportChapterRequest(
                project_id=project.id,
                chapter_id=chapter.id,
                storage_root=storage_root,
                directory=bad_dir,
            )
        )


@pytest.mark.mariadb
def test_chapter_zip_import_and_batch_ocr_reuse_partial_retry_export(
    s2_uow_factory, tmp_path: Path
) -> None:
    storage_root = tmp_path / "storage"
    zip_path = tmp_path / "ch.zip"
    tmp_imgs = tmp_path / "z_src"
    tmp_imgs.mkdir()
    for name, color in [
        ("1.png", (90, 110, 130)),
        ("2.png", (110, 90, 130)),
        ("10.png", (130, 110, 90)),
    ]:
        _make_panel_image(tmp_imgs / name, color)
    with zipfile.ZipFile(zip_path, "w") as zf:
        for p in tmp_imgs.iterdir():
            zf.write(p, arcname=p.name)

    catalog = CatalogService(s2_uow_factory, PillowImageReader())
    project = catalog.create_project(name="S2 Batch", slug=f"s2-bat-{uuid4().hex[:8]}")
    chapter = catalog.create_chapter(project_id=project.id, chapter_number="1")
    importer = ImportChapterUseCase(
        uow_factory=s2_uow_factory,
        image_reader=PillowImageReader(),
        zip_extractor=SafeZipArchiveExtractor(),
    )
    importer.execute(
        ImportChapterRequest(
            project_id=project.id,
            chapter_id=chapter.id,
            storage_root=storage_root,
            zip_path=zip_path,
        )
    )

    _CountingStubOcrEngine.init_count = 0
    partial_uc = _make_batch_uc(
        s2_uow_factory, storage_root, lambda _off: _CountingStubOcrEngine(fail_on_call={2})
    )
    job = partial_uc.create_job(
        project_id=project.id,
        chapter_id=chapter.id,
        options=BatchExecutionOptions(
            mode=BatchMode.SEGMENT_DIALOGUE_OCR, language=SupportedLanguage.SPANISH
        ),
    )
    partial_result = partial_uc.run_job(job.id, worker_id="w-1")
    assert _CountingStubOcrEngine.init_count == 1
    assert partial_result.status == BatchJobStatus.PARTIAL
    assert partial_result.succeeded_pages == 2
    assert partial_result.failed_pages == 1

    with s2_uow_factory() as uow:
        items_before = uow.batch_jobs.list_items(job.id)
    ok_page_1_run = items_before[0].processing_run_id
    failed_page_2_run = items_before[1].processing_run_id
    assert items_before[1].status == BatchItemStatus.FAILED

    exporter = ExportChapterUseCase(uow_factory=s2_uow_factory, storage_root=storage_root)
    partial_manifest_path = exporter.execute(chapter_id=chapter.id, job_id=job.id)
    partial_manifest = json.loads(partial_manifest_path.read_text(encoding="utf-8"))
    assert partial_manifest["is_partial"] is True
    assert len(partial_manifest["pages"]) == 3
    assert partial_manifest["pages"][1]["status"] == "failed"

    retry_uc = _make_batch_uc(s2_uow_factory, storage_root, lambda _off: _CountingStubOcrEngine())
    retried = retry_uc.retry_failed(job.id, worker_id="w-2")
    assert retried.status == BatchJobStatus.COMPLETED
    assert retried.succeeded_pages == 3
    assert retried.failed_pages == 0

    with s2_uow_factory() as uow:
        items_after = uow.batch_jobs.list_items(job.id)
    assert items_after[0].processing_run_id == ok_page_1_run
    assert items_after[1].processing_run_id != failed_page_2_run
    assert items_after[1].attempts == 2

    final_manifest_path = exporter.execute(chapter_id=chapter.id, job_id=job.id)
    final_manifest = json.loads(final_manifest_path.read_text(encoding="utf-8"))
    assert final_manifest["is_partial"] is False
    assert final_manifest["aggregated_metrics"]["completed_pages"] == 3


@pytest.mark.mariadb
def test_batch_cancel_recover_resume_and_concurrent_claim(s2_uow_factory, tmp_path: Path) -> None:
    storage_root = tmp_path / "storage"
    src_dir = tmp_path / "pages"
    src_dir.mkdir()
    for i in range(1, 5):
        _make_panel_image(src_dir / f"{i}.png", (70 + i * 20, 100, 130))

    catalog = CatalogService(s2_uow_factory, PillowImageReader())
    project = catalog.create_project(name="S2 Resil", slug=f"s2-res-{uuid4().hex[:8]}")
    chapter = catalog.create_chapter(project_id=project.id, chapter_number="1")
    ImportChapterUseCase(
        uow_factory=s2_uow_factory,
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

    uc = _make_batch_uc(s2_uow_factory, storage_root, lambda _off: _CountingStubOcrEngine())
    job = uc.create_job(
        project_id=project.id,
        chapter_id=chapter.id,
        options=BatchExecutionOptions(mode=BatchMode.SEGMENT_ONLY),
    )

    barrier = threading.Barrier(2)
    results: list[bool] = []
    lock = threading.Lock()

    def _try_claim(wid: str) -> None:
        barrier.wait()
        with s2_uow_factory() as uow:
            won = uow.batch_jobs.claim_job(job.id, wid)
            uow.commit()
        with lock:
            results.append(won is not None)

    t1 = threading.Thread(target=_try_claim, args=("worker-A",))
    t2 = threading.Thread(target=_try_claim, args=("worker-B",))
    t1.start()
    t2.start()
    t1.join()
    t2.join()
    assert sorted(results) == [False, True]

    with pytest.raises(PersistenceError, match="could not be claimed"):
        uc.run_job(job.id, worker_id="worker-C")

    with s2_uow_factory() as uow:
        active_job = uow.batch_jobs.get_job(job.id)
        assert active_job is not None
        assert active_job.lease_owner is not None
        item1 = uow.batch_jobs.claim_next_item(
            job.id, active_job.lease_owner, active_job.owner_generation
        )
        assert item1 is not None
        uow.commit()

    with pytest.raises(PersistenceError, match="actively owned"):
        uc.recover_interrupted(job.id)

    with s2_uow_factory() as uow:
        uow._session.execute(
            text("UPDATE batch_jobs SET lease_expires_at = '2020-01-01 00:00:00' WHERE id = :id"),
            {"id": str(job.id)},
        )
        uow.commit()

    assert uc.recover_interrupted(job.id) == 1
    with s2_uow_factory() as uow:
        assert uow.batch_jobs.get_job(job.id).status == BatchJobStatus.INTERRUPTED

    assert uc.cancel_job(job.id) is True
    resumed = uc.resume_job(job.id, worker_id="worker-D")
    assert resumed.status == BatchJobStatus.COMPLETED
    assert resumed.succeeded_pages == 4
