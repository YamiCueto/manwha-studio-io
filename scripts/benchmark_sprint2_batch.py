from __future__ import annotations

import json
import shutil
import tempfile
import time
from pathlib import Path
from uuid import uuid4

from PIL import Image, ImageDraw

from manhwa_ocr.application.use_cases import (
    BatchExecutionOptions,
    BatchProcessingUseCase,
    CatalogService,
    ExtractTextUseCase,
    ImportChapterUseCase,
    SegmentPanelsUseCase,
)
from manhwa_ocr.domain.models import (
    BatchMode,
    ImportChapterRequest,
    ReadingDirection,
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
    MemorySampler,
    PillowImageAnnotator,
    PillowImageReader,
    SafeZipArchiveExtractor,
    TopToBottomLeftToRightResolver,
)
from manhwa_ocr.infrastructure.ocr import PaddleOcrEngine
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

ROOT = Path(__file__).resolve().parent.parent
OUT_PATH = ROOT / "docs" / "evidence" / "sprint-02" / "benchmark" / "batch_metrics.json"


def _make_chapter_images(folder: Path, count: int) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    for i in range(1, count + 1):
        img = Image.new("RGB", (600, 820), color=(255, 255, 255))
        draw = ImageDraw.Draw(img)
        draw.rectangle([30, 30, 569, 380], fill=(85, 105, 140), outline=(20, 20, 20), width=4)
        draw.ellipse([70, 70, 340, 175], fill=(255, 255, 255), outline=(20, 20, 20), width=3)
        draw.text((130, 112), f"Page {i}", fill=(20, 20, 20))
        draw.rectangle([30, 430, 569, 780], fill=(105, 95, 130), outline=(20, 20, 20), width=4)
        img.save(folder / f"{i}.webp", format="WEBP", quality=92)


def _dir_size_bytes(path: Path) -> int:
    return sum(p.stat().st_size for p in path.rglob("*") if p.is_file())


def run_benchmarks() -> dict[str, object]:
    tcfg = TestDatabaseSettings()
    assert tcfg.name == ALLOWED_TEST_DB_NAME
    engine = create_database_engine(
        DatabaseSettings(
            _env_file=None,
            DB_HOST=tcfg.host,
            DB_PORT=tcfg.port,
            DB_NAME=tcfg.name,
            DB_USER=tcfg.user,
            DB_PASSWORD=tcfg.password,
        )
    )
    factory = create_session_factory(engine)
    uow_factory = lambda: SqlAlchemyUnitOfWork(factory)  # noqa: E731

    results: list[dict[str, object]] = []
    with tempfile.TemporaryDirectory(prefix="manhwa_s2_bench_") as tmp_str:
        tmp = Path(tmp_str)
        storage_root = tmp / "storage"
        storage_root.mkdir()
        catalog = CatalogService(uow_factory, PillowImageReader())
        importer = ImportChapterUseCase(
            uow_factory=uow_factory,
            image_reader=PillowImageReader(),
            zip_extractor=SafeZipArchiveExtractor(),
        )

        ocr_init_ms = 0
        shared_ocr_holder: list[PaddleOcrEngine] = []

        def _make_ocr(offline: bool) -> PaddleOcrEngine:
            nonlocal ocr_init_ms
            t0 = time.perf_counter()
            eng = PaddleOcrEngine(offline=offline)
            ocr_init_ms = round((time.perf_counter() - t0) * 1000)
            shared_ocr_holder.append(eng)
            return eng

        def _make_uc():
            return BatchProcessingUseCase(
                uow_factory=uow_factory,
                storage_root=storage_root,
                artifact_path_resolver=resolve_artifact_path,
                ocr_engine_factory=_make_ocr,
                extract_use_case_factory=lambda eng: ExtractTextUseCase(
                    image_reader=PillowImageReader(),
                    preprocessor=AdaptiveImagePreprocessor(),
                    ocr_engine=eng,
                    reading_order_resolver=TopToBottomLeftToRightResolver(),
                    result_repository=JsonOcrResultRepository(),
                    image_annotator=PillowImageAnnotator(),
                ),
                segment_use_case_factory=lambda get_eng: SegmentPanelsUseCase(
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
                ),
            )

        for count in (5, 10, 20):
            ch_dir = tmp / f"ch_{count}"
            _make_chapter_images(ch_dir, count)
            proj = catalog.create_project(name=f"Bench {count}", slug=f"b{count}-{uuid4().hex[:6]}")
            chap = catalog.create_chapter(project_id=proj.id, chapter_number=str(count))
            importer.execute(
                ImportChapterRequest(
                    project_id=proj.id,
                    chapter_id=chap.id,
                    storage_root=storage_root,
                    directory=ch_dir,
                )
            )
            batch_uc = _make_uc()
            job = batch_uc.create_job(
                project_id=proj.id,
                chapter_id=chap.id,
                options=BatchExecutionOptions(
                    mode=BatchMode.SEGMENT_ONLY,
                    reading_order=ReadingDirection.LTR,
                    offline=True,
                ),
            )
            with MemorySampler() as sampler:
                t0 = time.perf_counter()
                finished = batch_uc.run_job(job.id)
                total_ms = round((time.perf_counter() - t0) * 1000)
            proj_dir = storage_root / "projects" / str(proj.id)
            results.append(
                {
                    "mode": "segment_only",
                    "pages": count,
                    "status": finished.status.value,
                    "total_time_ms": total_ms,
                    "avg_page_ms": round(total_ms / count, 2),
                    "peak_python_tracked_mb": sampler.snapshot.peak_python_tracked_mb,
                    "peak_rss_mb": sampler.snapshot.peak_rss_mb,
                    "disk_bytes": _dir_size_bytes(proj_dir),
                }
            )
            shutil.rmtree(proj_dir, ignore_errors=True)

        ocr_dir = tmp / "ch_ocr_5"
        _make_chapter_images(ocr_dir, 5)
        proj = catalog.create_project(name="Bench OCR Reuse", slug=f"bocr-{uuid4().hex[:6]}")
        chap = catalog.create_chapter(project_id=proj.id, chapter_number="1")
        importer.execute(
            ImportChapterRequest(
                project_id=proj.id,
                chapter_id=chap.id,
                storage_root=storage_root,
                directory=ocr_dir,
            )
        )
        ocr_uc = _make_uc()
        ocr_job = ocr_uc.create_job(
            project_id=proj.id,
            chapter_id=chap.id,
            options=BatchExecutionOptions(
                mode=BatchMode.SEGMENT_DIALOGUE_OCR,
                language=SupportedLanguage.ENGLISH,
                offline=True,
            ),
        )
        with MemorySampler() as sampler:
            t0 = time.perf_counter()
            ocr_done = ocr_uc.run_job(ocr_job.id)
            ocr_total_ms = round((time.perf_counter() - t0) * 1000)
        ocr_proj_dir = storage_root / "projects" / str(proj.id)
        results.append(
            {
                "mode": "segment_dialogue_ocr_reused_engine",
                "pages": 5,
                "ocr_engine_instances": len(shared_ocr_holder),
                "ocr_init_wrapper_ms": ocr_init_ms,
                "status": ocr_done.status.value,
                "total_time_ms": ocr_total_ms,
                "avg_page_ms": round(ocr_total_ms / 5, 2),
                "peak_python_tracked_mb": sampler.snapshot.peak_python_tracked_mb,
                "peak_rss_mb": sampler.snapshot.peak_rss_mb,
                "disk_bytes": _dir_size_bytes(ocr_proj_dir),
            }
        )

    engine.dispose()
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    payload = {"database": ALLOWED_TEST_DB_NAME, "benchmarks": results}
    OUT_PATH.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return payload


if __name__ == "__main__":
    data = run_benchmarks()
    for row in data["benchmarks"]:
        print(
            f"{row['mode']} ({row['pages']}p): total={row['total_time_ms']} ms | "
            f"avg={row['avg_page_ms']} ms/p | rss={row['peak_rss_mb']} MB | "
            f"disk={row['disk_bytes']} B | status={row['status']}"
        )
