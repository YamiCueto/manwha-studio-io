from __future__ import annotations

import builtins
import json
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from PIL import Image, ImageDraw
from pydantic import ValidationError

from manhwa_ocr.application.use_cases import (
    CatalogService,
    ExtractTextUseCase,
    HybridRunPersister,
    SegmentPanelsUseCase,
)
from manhwa_ocr.domain.models import (
    Artifact,
    AssociationStatus,
    BoundingBox,
    Chapter,
    EngineMetadata,
    ExtractionRequest,
    Panel,
    PersistenceError,
    PreparedImage,
    ProcessingRun,
    Project,
    RawTextDetection,
    ReadingDirection,
    RunKind,
    RunStatus,
    SegmentationRequest,
    SourceImage,
    SupportedLanguage,
    TextRegion,
)
from manhwa_ocr.infrastructure.database.mappers import (
    artifact_from_orm,
    artifact_to_orm,
    chapter_from_orm,
    chapter_to_orm,
    project_from_orm,
    project_to_orm,
    run_from_orm,
    run_to_orm,
    source_image_from_orm,
    source_image_to_orm,
)
from manhwa_ocr.infrastructure.database.settings import (
    DatabaseSettings,
    TestDatabaseSettings,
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
)
from manhwa_ocr.infrastructure.segmentation import (
    DefaultPanelReadingOrderResolver,
    GeometricTextRegionAssociator,
    HeuristicDialogueCandidateDetector,
    OpenCvPanelDetector,
    PillowPanelImageExporter,
    PillowSegmentationAnnotator,
)
from manhwa_ocr.interfaces.cli.main import main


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
                text="Silencio",
                confidence=0.95,
                polygon=[(20.0, 20.0), (100.0, 20.0), (100.0, 50.0), (20.0, 50.0)],
            )
        ]


class _FailingAnnotator:
    def render(self, image, result, output_path: Path) -> Path:
        raise PersistenceError("simulated render failure")


class _InMemoryRepo:
    def __init__(self, store: dict) -> None:
        self._store = store

    def add(self, obj) -> None:
        self._store[obj.id] = obj

    def add_many(self, objs) -> None:
        for obj in objs:
            self._store[obj.id] = obj

    def get_by_id(self, obj_id: UUID):
        return self._store.get(obj_id)

    def get_by_slug(self, slug: str):
        return next((p for p in self._store.values() if p.slug == slug), None)

    def list_all(self):
        return list(self._store.values())

    def list_by_project(self, project_id: UUID):
        return [c for c in self._store.values() if c.project_id == project_id]

    def find_by_chapter_and_sha256(self, chapter_id: UUID, sha256: str):
        return next(
            (i for i in self._store.values() if i.chapter_id == chapter_id and i.sha256 == sha256),
            None,
        )

    def list_by_chapter(self, chapter_id: UUID):
        return [i for i in self._store.values() if i.chapter_id == chapter_id]

    def assert_run_active(self, run_id: UUID):
        run = self._store[run_id]
        if run.status not in {RunStatus.PENDING, RunStatus.RUNNING}:
            raise PersistenceError(f"ProcessingRun '{run_id}' is finalized.")
        return run

    def update_status(self, run_id: UUID, status: RunStatus, **kwargs) -> None:
        if kwargs.get("require_active"):
            self.assert_run_active(run_id)
        run = self._store[run_id]
        updates = {"status": status}
        for key in (
            "error_message",
            "metrics_json",
            "warnings_json",
            "engine_name",
            "engine_model",
            "engine_device",
            "engine_language",
        ):
            if kwargs.get(key) is not None:
                updates[key] = kwargs[key]
        self._store[run_id] = run.model_copy(update=updates)

    def save_run_details(self, **kwargs) -> None:
        self._store.setdefault("details", []).append(kwargs)

    def list_by_image(self, source_image_id: UUID):
        return [
            r
            for r in self._store.values()
            if getattr(r, "source_image_id", None) == source_image_id
        ]

    def list_by_run(self, run_id: UUID):
        return [a for a in self._store.values() if a.run_id == run_id]


class _FakeUoW:
    def __init__(self, state: dict[str, dict]) -> None:
        self._state = state
        self.committed = False
        self.rolled_back = False
        self.projects = _InMemoryRepo(state["projects"])
        self.chapters = _InMemoryRepo(state["chapters"])
        self.source_images = _InMemoryRepo(state["images"])
        self.runs = _InMemoryRepo(state["runs"])
        self.artifacts = _InMemoryRepo(state["artifacts"])

    def __enter__(self) -> _FakeUoW:
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        if exc_type is not None:
            self.rollback()

    def commit(self) -> None:
        self.committed = True

    def rollback(self) -> None:
        self.rolled_back = True


def _make_sample_image(path: Path) -> None:
    img = Image.new("RGB", (400, 500), color=(255, 255, 255))
    draw = ImageDraw.Draw(img)
    draw.rectangle([30, 30, 369, 229], fill=(95, 115, 145), outline=(20, 20, 20), width=4)
    draw.rectangle([30, 270, 369, 469], fill=(110, 125, 155), outline=(20, 20, 20), width=4)
    img.save(path, format="PNG")


def test_extract_same_filename_twice_produces_isolated_uuid_runs(tmp_path: Path) -> None:
    ch1 = tmp_path / "ch1" / "page.png"
    ch2 = tmp_path / "ch2" / "page.png"
    ch1.parent.mkdir()
    ch2.parent.mkdir()
    _make_sample_image(ch1)
    _make_sample_image(ch2)

    use_case = ExtractTextUseCase(
        image_reader=PillowImageReader(),
        preprocessor=AdaptiveImagePreprocessor(),
        ocr_engine=_StubOcrEngine(),
        reading_order_resolver=TopToBottomLeftToRightResolver(),
        result_repository=JsonOcrResultRepository(),
        image_annotator=PillowImageAnnotator(),
    )
    out = tmp_path / "out"
    a1 = use_case.execute(
        ExtractionRequest(input_path=ch1, output_dir=out, language=SupportedLanguage.SPANISH)
    )
    a2 = use_case.execute(
        ExtractionRequest(input_path=ch2, output_dir=out, language=SupportedLanguage.SPANISH)
    )

    assert a1.run_id != a2.run_id
    assert UUID(a1.run_id) and UUID(a2.run_id)
    assert a1.json_path != a2.json_path
    assert a1.json_path.exists() and a2.json_path.exists()


def test_segment_failure_cleans_staging_and_preserves_prior_runs(tmp_path: Path) -> None:
    img_path = tmp_path / "page.png"
    _make_sample_image(img_path)
    out = tmp_path / "out"

    ok_uc = SegmentPanelsUseCase(
        image_reader=PillowImageReader(),
        panel_detector=OpenCvPanelDetector(),
        panel_reading_order_resolver=DefaultPanelReadingOrderResolver(),
        dialogue_detector=HeuristicDialogueCandidateDetector(),
        text_associator=GeometricTextRegionAssociator(),
        panel_exporter=PillowPanelImageExporter(),
        result_repository=JsonSegmentationResultRepository(),
        annotator=PillowSegmentationAnnotator(),
    )
    prior = ok_uc.execute(SegmentationRequest(input_path=img_path, output_dir=out))
    prior_bytes = prior.manifest_path.read_bytes()

    bad_uc = SegmentPanelsUseCase(
        image_reader=PillowImageReader(),
        panel_detector=OpenCvPanelDetector(),
        panel_reading_order_resolver=DefaultPanelReadingOrderResolver(),
        dialogue_detector=HeuristicDialogueCandidateDetector(),
        text_associator=GeometricTextRegionAssociator(),
        panel_exporter=PillowPanelImageExporter(),
        result_repository=JsonSegmentationResultRepository(),
        annotator=_FailingAnnotator(),
    )
    with pytest.raises(PersistenceError, match="simulated render failure"):
        bad_uc.execute(SegmentationRequest(input_path=img_path, output_dir=out))

    assert prior.manifest_path.read_bytes() == prior_bytes
    staging_leftovers = list((out / "runs").glob(".staging_*"))
    assert staging_leftovers == []


def test_associator_distinguishes_repeated_identical_dialogues_by_region_id() -> None:
    panels = [
        Panel(
            id="panel_001",
            bbox=BoundingBox(x1=20, y1=20, x2=400, y2=220),
            reading_order=1,
            confidence=0.95,
            detection_method="test",
            has_clear_border=True,
            requires_review=False,
        ),
        Panel(
            id="panel_002",
            bbox=BoundingBox(x1=20, y1=260, x2=400, y2=460),
            reading_order=2,
            confidence=0.95,
            detection_method="test",
            has_clear_border=True,
            requires_review=False,
        ),
    ]
    regions = [
        TextRegion(
            id="region_001",
            text="Silencio",
            confidence=0.96,
            polygon=[[40, 40], [140, 40], [140, 70], [40, 70]],
            reading_order=1,
            requires_review=False,
        ),
        TextRegion(
            id="region_002",
            text="Silencio",
            confidence=0.52,
            polygon=[[220, 80], [320, 80], [320, 110], [220, 110]],
            reading_order=2,
            requires_review=True,
        ),
        TextRegion(
            id="region_003",
            text="Silencio",
            confidence=0.98,
            polygon=[[60, 300], [160, 300], [160, 330], [60, 330]],
            reading_order=3,
            requires_review=False,
        ),
    ]

    assocs = GeometricTextRegionAssociator().associate(panels, regions, [], ReadingDirection.LTR)
    by_id = {item.region_id: item for item in assocs}
    assert len(by_id) == 3
    assert by_id["region_001"].panel_id == "panel_001"
    assert by_id["region_001"].requires_review is False
    assert by_id["region_002"].panel_id == "panel_001"
    assert by_id["region_002"].requires_review is True
    assert by_id["region_003"].panel_id == "panel_002"
    assert by_id["region_003"].status == AssociationStatus.ASSIGNED


def test_settings_redacts_secrets_and_enforces_test_schema() -> None:
    db = DatabaseSettings(
        _env_file=None,
        DB_HOST="127.0.0.1",
        DB_PORT=3306,
        DB_NAME="manhwa_studio",
        DB_USER="manhwa_app",
        DB_PASSWORD="super_secret_value",
    )
    assert "super_secret_value" not in db.redacted_summary()
    assert "super_secret_value" not in repr(db)

    with pytest.raises(ValidationError, match="Only 'manhwa_studio_test' is allowed"):
        TestDatabaseSettings(_env_file=None, TEST_DB_NAME="manhwa_studio")


def test_orm_mappers_round_trip_domain_entities() -> None:
    now = datetime(2026, 12, 25, 14, 0, tzinfo=UTC)
    project = Project(
        id=uuid4(), name="Proyecto Test", slug="proyecto-test", created_at=now, updated_at=now
    )
    assert project_from_orm(project_to_orm(project)) == project

    chapter = Chapter(
        id=uuid4(),
        project_id=project.id,
        chapter_number="001",
        title="Inicio",
        created_at=now,
        updated_at=now,
    )
    assert chapter_from_orm(chapter_to_orm(chapter)) == chapter

    image = SourceImage(
        id=uuid4(),
        chapter_id=chapter.id,
        filename="p1.webp",
        sha256="a" * 64,
        image_format="WEBP",
        width=690,
        height=2000,
        created_at=now,
    )
    assert source_image_from_orm(source_image_to_orm(image)) == image

    run = ProcessingRun(
        id=uuid4(),
        source_image_id=image.id,
        run_kind=RunKind.SEGMENTATION,
        status=RunStatus.COMPLETED,
        schema_version="1.0.0",
        config_json={"reading_order": "ltr"},
        warnings_json=["warn"],
        metrics_json={"panels_detected": 2},
        created_at=now,
    )
    assert run_from_orm(run_to_orm(run)) == run

    artifact = Artifact(
        id=uuid4(),
        run_id=run.id,
        artifact_type="segmentation_manifest",
        relative_path="runs/x/page.segmentation.json",
        sha256="b" * 64,
        size_bytes=512,
        mime_type="application/json",
        created_at=now,
    )
    assert artifact_from_orm(artifact_to_orm(artifact)) == artifact


def test_catalog_and_hybrid_persister_lifecycle_and_validation(tmp_path: Path) -> None:
    state: dict[str, dict] = {
        "projects": {},
        "chapters": {},
        "images": {},
        "runs": {},
        "artifacts": {},
    }
    uow_factory = lambda: _FakeUoW(state)  # noqa: E731
    catalog = CatalogService(uow_factory, PillowImageReader())

    p1 = catalog.create_project(name="Alpha", slug="alpha")
    p2 = catalog.create_project(name="Beta", slug="beta")
    c1 = catalog.create_chapter(project_id=p1.id, chapter_number="1")
    with pytest.raises(PersistenceError, match="does not belong"):
        catalog.validate_project_chapter(p2.id, c1.id)

    img_path = tmp_path / "page.png"
    _make_sample_image(img_path)
    src = catalog.register_image(chapter_id=c1.id, image_path=img_path)

    persister = HybridRunPersister(uow_factory)
    run_uuid = uuid4()
    persister.create_pending_run(
        run_id=run_uuid,
        source_image_id=src.id,
        run_kind=RunKind.OCR,
        config_json={"lang": "es"},
    )
    assert state["runs"][run_uuid].status == RunStatus.PENDING
    persister.mark_running(run_uuid)
    assert state["runs"][run_uuid].status == RunStatus.RUNNING
    persister.mark_failed(run_uuid, "boom")
    assert state["runs"][run_uuid].status == RunStatus.FAILED
    assert state["runs"][run_uuid].error_message == "boom"


def test_cli_segment_without_persist_db_never_imports_sqlalchemy(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    img_path = tmp_path / "page.png"
    _make_sample_image(img_path)

    real_import = builtins.__import__

    def _forbid_sqlalchemy(name: str, *args, **kwargs):
        if name == "sqlalchemy" or name.startswith("sqlalchemy."):
            raise AssertionError("sqlalchemy must not be imported without --persist-db.")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", _forbid_sqlalchemy)
    code = main(
        ["segment", "--input", str(img_path), "--output", str(tmp_path / "out"), "--offline"]
    )
    assert code == 0
    runs = [p for p in (tmp_path / "out" / "runs").iterdir() if p.is_dir()]
    assert len(runs) == 1
    manifest = json.loads((runs[0] / "page.segmentation.json").read_text(encoding="utf-8"))
    assert manifest["metrics"]["peak_rss_mb"] is not None
    assert manifest["metrics"]["rss_sampling_method"] == "sampled"


def test_cli_rejects_incomplete_persist_db_arguments(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    img_path = tmp_path / "page.png"
    _make_sample_image(img_path)
    code = main(
        ["segment", "--input", str(img_path), "--output", str(tmp_path / "out"), "--persist-db"]
    )
    assert code == 2
    assert "--project-id and --chapter-id are required" in capsys.readouterr().err
