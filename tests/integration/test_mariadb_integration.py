from __future__ import annotations

import os
from pathlib import Path
from uuid import uuid4

import pytest
from PIL import Image, ImageDraw
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from manhwa_ocr.application.use_cases import (
    CatalogService,
    ExtractTextUseCase,
    HybridRunPersister,
    SegmentPanelsUseCase,
)
from manhwa_ocr.domain.models import (
    Chapter,
    EngineMetadata,
    ExtractionRequest,
    PreparedImage,
    Project,
    RawTextDetection,
    ReadingDirection,
    RunKind,
    RunStatus,
    SegmentationRequest,
    StoredPanel,
    StoredTextAssociation,
    StoredTextRegion,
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
                text="안녕하세요 ¿Mañana? こんにちは",
                confidence=0.96,
                polygon=[(40.0, 50.0), (260.0, 50.0), (260.0, 90.0), (40.0, 90.0)],
            )
        ]


def _make_sample_image(path: Path) -> None:
    img = Image.new("RGB", (400, 500), color=(255, 255, 255))
    draw = ImageDraw.Draw(img)
    draw.rectangle([20, 20, 379, 229], fill=(95, 115, 145), outline=(20, 20, 20), width=4)
    draw.rectangle([20, 270, 379, 479], fill=(110, 125, 155), outline=(20, 20, 20), width=4)
    img.save(path, format="PNG")


@pytest.fixture(scope="module")
def mariadb_uow_factory():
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
        active_db = conn.execute(text("SELECT DATABASE()")).scalar_one()
        assert active_db == ALLOWED_TEST_DB_NAME
    try:
        yield lambda: SqlAlchemyUnitOfWork(factory)
    finally:
        engine.dispose()


@pytest.mark.mariadb
def test_mariadb_insert_select_update_delete_and_cross_session_commit(
    mariadb_uow_factory,
) -> None:
    project_id = uuid4()
    slug = f"crud-{uuid4().hex[:10]}"
    initial = Project(id=project_id, name="한글 日本語 Español", slug=slug, description="v1")

    with mariadb_uow_factory() as uow:
        uow.projects.add(initial)
        uow.flush()
        loaded = uow.projects.get_by_id(project_id)
        assert loaded is not None
        assert loaded.name == "한글 日本語 Español"
        uow.commit()

    with mariadb_uow_factory() as uow:
        reloaded = uow.projects.get_by_id(project_id)
        assert reloaded is not None
        assert reloaded.slug == slug
        uow.projects.update(
            reloaded.model_copy(update={"name": "Actualizado 한글", "description": "v2"})
        )
        uow.commit()

    with mariadb_uow_factory() as uow:
        after_update = uow.projects.get_by_id(project_id)
        assert after_update is not None
        assert after_update.name == "Actualizado 한글"
        assert after_update.description == "v2"
        assert uow.projects.delete(project_id) is True
        uow.commit()

    with mariadb_uow_factory() as uow:
        assert uow.projects.get_by_id(project_id) is None


@pytest.mark.mariadb
def test_mariadb_rollback_after_flush_leaves_no_row(mariadb_uow_factory) -> None:
    project_id = uuid4()
    slug = f"rb-{uuid4().hex[:10]}"
    with mariadb_uow_factory() as uow:
        uow.projects.add(Project(id=project_id, name="Rollback 한글", slug=slug))
        uow.flush()
        assert uow.projects.get_by_id(project_id) is not None
        uow.rollback()

    with mariadb_uow_factory() as uow:
        assert uow.projects.get_by_id(project_id) is None


@pytest.mark.mariadb
def test_mariadb_foreign_key_and_cross_run_association_rejected(
    mariadb_uow_factory, tmp_path: Path
) -> None:
    with mariadb_uow_factory() as uow:
        uow.chapters.add(Chapter(id=uuid4(), project_id=uuid4(), chapter_number="1"))
        with pytest.raises(IntegrityError):
            uow.flush()
        uow.rollback()

    catalog = CatalogService(mariadb_uow_factory, PillowImageReader())
    persister = HybridRunPersister(mariadb_uow_factory)
    project = catalog.create_project(name="FK Test", slug=f"fk-{uuid4().hex[:8]}")
    chapter = catalog.create_chapter(project_id=project.id, chapter_number="001")
    img_path = tmp_path / "fk.png"
    _make_sample_image(img_path)
    src = catalog.register_image(chapter_id=chapter.id, image_path=img_path)

    run_a = uuid4()
    run_b = uuid4()
    persister.create_pending_run(
        run_id=run_a, source_image_id=src.id, run_kind=RunKind.SEGMENTATION, config_json={}
    )
    persister.create_pending_run(
        run_id=run_b, source_image_id=src.id, run_kind=RunKind.SEGMENTATION, config_json={}
    )

    panel_a = StoredPanel(
        id=uuid4(),
        run_id=run_a,
        local_id="panel_001",
        reading_order=1,
        x1=0,
        y1=0,
        x2=100,
        y2=100,
        confidence=0.95,
        detection_method="test",
        has_clear_border=True,
        requires_review=False,
    )
    region_b = StoredTextRegion(
        id=uuid4(),
        run_id=run_b,
        local_id="region_001",
        reading_order=1,
        text="cross-run",
        confidence=0.95,
        polygon_json=[[10, 10], [50, 10], [50, 40], [10, 40]],
        requires_review=False,
    )
    with mariadb_uow_factory() as uow:
        uow.runs.save_run_details(
            panels=[panel_a],
            text_regions=[region_b],
            dialogue_candidates=[],
            text_associations=[],
        )
        uow.commit()

    bad_assoc = StoredTextAssociation(
        id=uuid4(),
        run_id=run_b,
        text_region_id=region_b.id,
        panel_id=panel_a.id,
        status="assigned",
        reading_order=1,
        overlap_ratio=1.0,
        global_x1=10,
        global_y1=10,
        global_x2=51,
        global_y2=41,
        requires_review=False,
    )
    with mariadb_uow_factory() as uow:
        uow.runs.save_run_details(
            panels=[], text_regions=[], dialogue_candidates=[], text_associations=[bad_assoc]
        )
        with pytest.raises(IntegrityError):
            uow.flush()
        uow.rollback()


@pytest.mark.mariadb
def test_mariadb_full_ocr_and_segmentation_persistence(mariadb_uow_factory, tmp_path: Path) -> None:
    storage_root = tmp_path / "storage"
    storage_root.mkdir()
    img_path = tmp_path / "page.png"
    _make_sample_image(img_path)

    catalog = CatalogService(mariadb_uow_factory, PillowImageReader())
    persister = HybridRunPersister(mariadb_uow_factory)
    project = catalog.create_project(name="Full 한글", slug=f"full-{uuid4().hex[:8]}")
    chapter = catalog.create_chapter(project_id=project.id, chapter_number="001")
    src = catalog.register_image(chapter_id=chapter.id, image_path=img_path)

    image_out = (
        storage_root
        / "projects"
        / str(project.id)
        / "chapters"
        / str(chapter.id)
        / "images"
        / str(src.id)
    )

    ocr_run_id = uuid4()
    persister.create_pending_run(
        run_id=ocr_run_id, source_image_id=src.id, run_kind=RunKind.OCR, config_json={"lang": "es"}
    )
    persister.mark_running(ocr_run_id)
    ocr_uc = ExtractTextUseCase(
        image_reader=PillowImageReader(),
        preprocessor=AdaptiveImagePreprocessor(),
        ocr_engine=_StubOcrEngine(),
        reading_order_resolver=TopToBottomLeftToRightResolver(),
        result_repository=JsonOcrResultRepository(),
        image_annotator=PillowImageAnnotator(),
    )
    ocr_artifacts = ocr_uc.execute(
        ExtractionRequest(
            input_path=img_path,
            output_dir=image_out,
            language=SupportedLanguage.SPANISH,
            run_id=str(ocr_run_id),
        )
    )
    persister.complete_ocr_run(artifacts=ocr_artifacts, storage_root=storage_root)

    seg_run_id = uuid4()
    persister.create_pending_run(
        run_id=seg_run_id,
        source_image_id=src.id,
        run_kind=RunKind.SEGMENTATION,
        config_json={"ocr": True, "lang": "es"},
    )
    persister.mark_running(seg_run_id)
    seg_uc = SegmentPanelsUseCase(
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
        ocr_engine_factory=_StubOcrEngine,
    )
    seg_artifacts = seg_uc.execute(
        SegmentationRequest(
            input_path=img_path,
            output_dir=image_out,
            reading_order=ReadingDirection.LTR,
            detect_dialogue=True,
            run_ocr=True,
            language=SupportedLanguage.SPANISH,
            run_id=str(seg_run_id),
        )
    )
    persister.complete_segmentation_run(artifacts=seg_artifacts, storage_root=storage_root)

    with mariadb_uow_factory() as uow:
        ocr_row = uow.runs.get_by_id(ocr_run_id)
        seg_row = uow.runs.get_by_id(seg_run_id)
        assert ocr_row is not None and ocr_row.status == RunStatus.COMPLETED
        assert seg_row is not None and seg_row.status == RunStatus.COMPLETED
        ocr_arts = uow.artifacts.list_by_run(ocr_run_id)
        seg_arts = uow.artifacts.list_by_run(seg_run_id)
        assert len(ocr_arts) == 2
        assert len(seg_arts) >= 2
        for art in [*ocr_arts, *seg_arts]:
            resolved = resolve_artifact_path(storage_root, art.relative_path)
            assert resolved.is_file()
