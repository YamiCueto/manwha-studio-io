from __future__ import annotations

import io
import json
import os
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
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
    BatchMode,
    EngineMetadata,
    ImportChapterRequest,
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
from manhwa_ocr.interfaces.api import create_app
from manhwa_ocr.interfaces.worker import run_worker_loop


class _StubOcr:
    def metadata(self, language: SupportedLanguage, device: str) -> EngineMetadata:
        return EngineMetadata(name="PaddleOCR", model="PP-OCRv5", device=device, language=language)

    def recognize(
        self, image: PreparedImage, language: SupportedLanguage, device: str
    ) -> list[RawTextDetection]:
        return [
            RawTextDetection(
                text="Texto detectado",
                confidence=0.72,
                polygon=[(40.0, 60.0), (220.0, 60.0), (220.0, 100.0), (40.0, 100.0)],
            )
        ]


def _make_panel_png_bytes(color: tuple[int, int, int]) -> bytes:
    img = Image.new("RGB", (340, 440), color=(255, 255, 255))
    draw = ImageDraw.Draw(img)
    draw.rectangle([20, 20, 319, 200], fill=color, outline=(20, 20, 20), width=4)
    draw.rectangle([20, 235, 319, 419], fill=color, outline=(20, 20, 20), width=4)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


@pytest.fixture(scope="module")
def s3_env():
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
        yield engine, lambda: SqlAlchemyUnitOfWork(factory)
    finally:
        engine.dispose()


@pytest.mark.mariadb
def test_atomic_fencing_blocks_stale_run_completion_and_reactivation(
    s3_env, tmp_path: Path
) -> None:
    _engine, uow_factory = s3_env
    storage_root = tmp_path / "storage"
    src_dir = tmp_path / "src"
    src_dir.mkdir()
    img_path = src_dir / "1.png"
    img_path.write_bytes(_make_panel_png_bytes((110, 120, 140)))

    catalog = CatalogService(uow_factory, PillowImageReader())
    project = catalog.create_project(name="S3 Fence", slug=f"s3-f-{uuid4().hex[:8]}")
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

    def _extract_factory(eng):
        return ExtractTextUseCase(
            image_reader=PillowImageReader(),
            preprocessor=AdaptiveImagePreprocessor(),
            ocr_engine=eng,
            reading_order_resolver=TopToBottomLeftToRightResolver(),
            result_repository=JsonOcrResultRepository(),
            image_annotator=PillowImageAnnotator(),
        )

    def _segment_factory(get_eng):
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
            ocr_engine_factory=get_eng,
        )

    batch_uc = BatchProcessingUseCase(
        uow_factory=uow_factory,
        storage_root=storage_root,
        artifact_path_resolver=resolve_artifact_path,
        ocr_engine_factory=lambda _off: _StubOcr(),
        extract_use_case_factory=_extract_factory,
        segment_use_case_factory=_segment_factory,
    )
    job = batch_uc.create_job(
        project_id=project.id,
        chapter_id=chapter.id,
        options=BatchExecutionOptions(mode=BatchMode.SEGMENT_ONLY),
    )

    with uow_factory() as uow:
        old_gen = uow.batch_jobs.claim_job(job.id, "stale-worker", lease_seconds=60)
        assert old_gen == 1
        item = uow.batch_jobs.claim_next_item(job.id, "stale-worker", old_gen)
        assert item is not None
        uow.commit()

    persister = HybridRunPersister(uow_factory)
    run_id = uuid4()
    persister.create_pending_run(
        run_id=run_id,
        source_image_id=item.source_image_id,
        run_kind=RunKind.SEGMENTATION,
        config_json={},
    )
    persister.mark_running(run_id)
    with uow_factory() as uow:
        uow.batch_jobs.attach_item_run(
            item.id,
            processing_run_id=run_id,
            worker_id="stale-worker",
            owner_generation=old_gen,
        )
        uow.commit()

    with uow_factory() as uow:
        uow._session.execute(
            text("UPDATE batch_jobs SET lease_expires_at = '2020-01-01 00:00:00' WHERE id = :id"),
            {"id": str(job.id)},
        )
        uow.commit()

    assert batch_uc.reconcile_orphaned_runs(job.id) == 1
    with uow_factory() as uow:
        assert uow.runs.get_by_id(run_id).status == RunStatus.FAILED

    with pytest.raises(PersistenceError, match="not running|does not own|Stale owner|finalized"):
        persister.mark_failed(
            run_id,
            "stale overwrite attempt",
            owner_guard=(job.id, "stale-worker", old_gen),
        )

    with pytest.raises(PersistenceError, match="finalized"):
        persister.mark_failed(run_id, "reactivation attempt")

    with uow_factory() as uow:
        assert uow.runs.get_by_id(run_id).status == RunStatus.FAILED
        assert "Orphaned" in (uow.runs.get_by_id(run_id).error_message or "")

    finished = batch_uc.resume_job(job.id, worker_id="healthy-worker")
    assert finished.status.value == "completed"


@pytest.mark.mariadb
def test_api_full_flow_worker_reviews_conflict_and_export(s3_env, tmp_path: Path) -> None:
    engine, uow_factory = s3_env
    storage_root = tmp_path / "storage"
    storage_root.mkdir()
    app = create_app(engine=engine, storage_root=storage_root)

    with TestClient(app) as client:
        health = client.get("/api/v1/health")
        assert health.status_code == 200
        assert health.json()["database_connected"] is True
        assert health.json()["alembic_revision"] == "0004_human_reviews"

        slug = f"s3-api-{uuid4().hex[:8]}"
        proj = client.post(
            "/api/v1/projects",
            json={"name": "Proyecto API S3", "slug": slug},
            headers={"Origin": "http://127.0.0.1:4200"},
        )
        assert proj.status_code == 201
        project_id = proj.json()["id"]

        chap = client.post(
            f"/api/v1/projects/{project_id}/chapters",
            json={"chapter_number": "001", "title": "Prueba S3"},
        )
        assert chap.status_code == 201
        chapter_id = chap.json()["id"]

        imp = client.post(
            f"/api/v1/chapters/{chapter_id}/import",
            files=[
                ("files", ("1.png", _make_panel_png_bytes((100, 120, 150)), "image/png")),
                ("files", ("2.png", _make_panel_png_bytes((130, 110, 140)), "image/png")),
            ],
        )
        assert imp.status_code == 201
        assert imp.json()["pages_imported"] == 2

        pages_resp = client.get(f"/api/v1/chapters/{chapter_id}/pages?limit=10&offset=0")
        assert pages_resp.status_code == 200
        assert pages_resp.json()["total"] == 2
        page1 = pages_resp.json()["items"][0]
        page1_id = page1["id"]

        img_resp = client.get(page1["image_url"])
        assert img_resp.status_code == 200
        assert img_resp.headers["content-type"] == "image/png"

        job_resp = client.post(
            "/api/v1/jobs",
            json={
                "project_id": project_id,
                "chapter_id": chapter_id,
                "mode": "segment_only",
                "reading_order": "ltr",
                "offline": True,
            },
        )
        assert job_resp.status_code == 202
        assert job_resp.json()["status"] == "pending"
        job_id = job_resp.json()["id"]

        processed = run_worker_loop(
            uow_factory=uow_factory,
            storage_root=storage_root,
            worker_id="s3-test-worker",
            once=True,
            target_job_id=UUID(job_id),
        )
        assert processed >= 1

        job_detail = client.get(f"/api/v1/jobs/{job_id}")
        assert job_detail.status_code == 200
        assert job_detail.json()["status"] == "completed"
        run_id = job_detail.json()["items"][0]["processing_run_id"]
        assert run_id is not None

        run_detail = client.get(f"/api/v1/runs/{run_id}")
        assert run_detail.status_code == 200
        assert len(run_detail.json()["panels"]) == 2
        first_artifact_url = run_detail.json()["artifacts"][0]["content_url"]
        assert client.get(first_artifact_url).status_code == 200

        editor = client.get(f"/api/v1/pages/{page1_id}/editor")
        assert editor.status_code == 200
        assert editor.json()["review"] is None

        save_v1 = client.put(
            f"/api/v1/pages/{page1_id}/review",
            json={
                "expected_version": 0,
                "processing_run_id": run_id,
                "panels": [
                    {
                        "id": "panel_001",
                        "source_panel_id": "panel_001",
                        "reading_order": 1,
                        "bbox": {"x1": 20, "y1": 20, "x2": 320, "y2": 200},
                    }
                ],
                "regions": [
                    {
                        "id": "region_manual_001",
                        "reading_order": 1,
                        "original_text": "No podemos esperr",
                        "corrected_text": "No podemos esperar.",
                        "classification": "dialogue",
                        "bbox": {"x1": 40, "y1": 50, "x2": 240, "y2": 110},
                        "confidence": 0.72,
                        "requires_review": False,
                        "is_manual": True,
                    }
                ],
                "notes": "Correccion validada.",
            },
        )
        assert save_v1.status_code == 200
        assert save_v1.json()["version"] == 1

        conflict = client.put(
            f"/api/v1/pages/{page1_id}/review",
            json={
                "expected_version": 0,
                "processing_run_id": run_id,
                "panels": [],
                "regions": [],
            },
        )
        assert conflict.status_code == 409
        assert conflict.json()["error"]["code"] == "conflict"

        save_v2 = client.put(
            f"/api/v1/pages/{page1_id}/review",
            json={
                "expected_version": 1,
                "processing_run_id": run_id,
                "panels": save_v1.json()["panels"],
                "regions": [
                    {
                        **save_v1.json()["regions"][0],
                        "corrected_text": "¡No podemos esperar!",
                    }
                ],
                "notes": "Version 2",
            },
        )
        assert save_v2.status_code == 200
        assert save_v2.json()["version"] == 2

        history = client.get(f"/api/v1/pages/{page1_id}/review/history")
        assert history.status_code == 200
        assert [r["version"] for r in history.json()] == [2, 1]

        export_resp = client.post(f"/api/v1/chapters/{chapter_id}/export?job_id={job_id}")
        assert export_resp.status_code == 200
        manifest = export_resp.json()["manifest"]
        assert manifest["aggregated_metrics"]["reviewed_pages"] == 1
        assert manifest["pages"][0]["has_review"] is True
        assert manifest["pages"][0]["review_version"] == 2
        assert (
            manifest["pages"][0]["review"]["regions"][0]["corrected_text"] == "¡No podemos esperar!"
        )
        assert len(manifest["pages"][0]["panels"]) == 2
        assert isinstance(json.dumps(manifest), str)

        assert UUID(page1_id)
