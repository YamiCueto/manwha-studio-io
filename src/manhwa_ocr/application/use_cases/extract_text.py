from __future__ import annotations

import shutil
import time
from dataclasses import dataclass
from pathlib import Path
from uuid import UUID, uuid4

from manhwa_ocr.domain.models import (
    SCHEMA_VERSION,
    ExtractionRequest,
    OcrResult,
    PersistenceError,
    ProcessingMetrics,
    SourceMetadata,
    TextRegion,
    normalize_polygon,
)
from manhwa_ocr.domain.ports import (
    ImageAnnotator,
    ImagePreprocessor,
    ImageReader,
    OcrEngine,
    OcrResultRepository,
    ReadingOrderResolver,
)


@dataclass(frozen=True)
class ExtractionArtifacts:
    run_id: str
    run_dir: Path
    result: OcrResult
    json_path: Path
    annotated_image_path: Path


def _resolve_run_id(raw: str | None) -> str:
    if raw is None:
        return str(uuid4())
    return str(UUID(raw))


def _ensure_safe_target(target_path: Path, input_path: Path) -> None:
    if target_path.resolve() == input_path.resolve():
        raise PersistenceError(f"Output path would overwrite input image: {input_path}")


class ExtractTextUseCase:
    def __init__(
        self,
        *,
        image_reader: ImageReader,
        preprocessor: ImagePreprocessor,
        ocr_engine: OcrEngine,
        reading_order_resolver: ReadingOrderResolver,
        result_repository: OcrResultRepository,
        image_annotator: ImageAnnotator,
    ) -> None:
        self._image_reader = image_reader
        self._preprocessor = preprocessor
        self._ocr_engine = ocr_engine
        self._reading_order_resolver = reading_order_resolver
        self._result_repository = result_repository
        self._image_annotator = image_annotator

    def execute(self, request: ExtractionRequest) -> ExtractionArtifacts:
        run_id = _resolve_run_id(request.run_id)
        started_at = time.perf_counter()

        loaded_image = self._image_reader.read(request.input_path)
        prepared_image = self._preprocessor.prepare(loaded_image)
        raw_detections = self._ocr_engine.recognize(
            prepared_image,
            language=request.language,
            device=request.device,
        )

        transform = prepared_image.transform
        preliminary_regions: list[TextRegion] = []
        for index, detection in enumerate(raw_detections, start=1):
            text = detection.text.strip()
            if not text or len(detection.polygon) < 3:
                continue
            confidence = min(max(float(detection.confidence), 0.0), 1.0)
            polygon = normalize_polygon(
                detection.polygon,
                scale_x=transform.scale_x,
                scale_y=transform.scale_y,
                max_width=loaded_image.width,
                max_height=loaded_image.height,
                offset_x=transform.offset_x + detection.offset_x,
                offset_y=transform.offset_y + detection.offset_y,
            )
            preliminary_regions.append(
                TextRegion(
                    id=f"region_{index:03d}",
                    text=text,
                    confidence=round(confidence, 4),
                    polygon=[[x, y] for x, y in polygon],
                    reading_order=index,
                    type="unclassified",
                    speaker_id=None,
                    requires_review=confidence < request.min_confidence,
                )
            )

        ordered_regions = self._reading_order_resolver.resolve(preliminary_regions)
        final_regions = [
            region.model_copy(update={"id": f"region_{order:03d}", "reading_order": order})
            for order, region in enumerate(ordered_regions, start=1)
        ]

        elapsed_ms = round((time.perf_counter() - started_at) * 1000)
        result = OcrResult(
            schema_version=SCHEMA_VERSION,
            source=SourceMetadata(
                filename=loaded_image.filename,
                width=loaded_image.width,
                height=loaded_image.height,
            ),
            engine=self._ocr_engine.metadata(language=request.language, device=request.device),
            regions=final_regions,
            metrics=ProcessingMetrics(
                processing_time_ms=max(elapsed_ms, 0),
                regions_detected=len(final_regions),
            ),
        )

        stem = request.input_path.stem
        runs_parent = request.output_dir / "runs"
        staging_dir = runs_parent / f".staging_{run_id}"
        final_dir = runs_parent / run_id
        if final_dir.exists():
            raise PersistenceError(f"Run directory already exists: {final_dir}")
        try:
            staging_dir.mkdir(parents=True, exist_ok=False)
            staged_json = staging_dir / f"{stem}.ocr.json"
            staged_img = staging_dir / f"{stem}.annotated.png"
            _ensure_safe_target(final_dir / staged_json.name, request.input_path)
            _ensure_safe_target(final_dir / staged_img.name, request.input_path)
            self._result_repository.save(result, staged_json)
            self._image_annotator.render(loaded_image, result, staged_img)
            staging_dir.replace(final_dir)
        except Exception:
            if staging_dir.exists():
                shutil.rmtree(staging_dir, ignore_errors=True)
            raise

        return ExtractionArtifacts(
            run_id=run_id,
            run_dir=final_dir,
            result=result,
            json_path=final_dir / f"{stem}.ocr.json",
            annotated_image_path=final_dir / f"{stem}.annotated.png",
        )
