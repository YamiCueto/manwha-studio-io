from __future__ import annotations

import shutil
import time
import tracemalloc
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from uuid import UUID, uuid4

from manhwa_ocr.domain.models import (
    SEGMENTATION_SCHEMA_VERSION,
    AssociationStatus,
    BoundingBox,
    DialogueCandidate,
    DialogueCandidateKind,
    EngineMetadata,
    PersistenceError,
    SegmentationMetrics,
    SegmentationRequest,
    SegmentationResult,
    SourceMetadata,
    TextRegion,
    normalize_polygon,
)
from manhwa_ocr.domain.ports import (
    DialogueCandidateDetector,
    ImagePreprocessor,
    ImageReader,
    OcrEngine,
    PanelDetector,
    PanelImageExporter,
    PanelReadingOrderResolver,
    ReadingOrderResolver,
    SegmentationAnnotator,
    SegmentationResultRepository,
    TextRegionAssociator,
)


@dataclass(frozen=True)
class SegmentationArtifacts:
    run_id: str
    result: SegmentationResult
    bundle_dir: Path
    manifest_path: Path
    annotated_image_path: Path
    panel_paths: list[Path]


def _resolve_run_id(raw: str | None) -> str:
    if raw is None:
        return str(uuid4())
    return str(UUID(raw))


def _ensure_safe_target(target_path: Path, input_path: Path) -> None:
    if target_path.resolve() == input_path.resolve():
        raise PersistenceError(f"Output path would overwrite input image: {input_path}")


class SegmentPanelsUseCase:
    def __init__(
        self,
        *,
        image_reader: ImageReader,
        panel_detector: PanelDetector,
        panel_reading_order_resolver: PanelReadingOrderResolver,
        dialogue_detector: DialogueCandidateDetector,
        text_associator: TextRegionAssociator,
        panel_exporter: PanelImageExporter,
        result_repository: SegmentationResultRepository,
        annotator: SegmentationAnnotator,
        image_preprocessor: ImagePreprocessor | None = None,
        text_reading_order_resolver: ReadingOrderResolver | None = None,
        ocr_engine_factory: Callable[[], OcrEngine] | None = None,
        memory_sampler_factory: Callable[[], object] | None = None,
    ) -> None:
        self._image_reader = image_reader
        self._panel_detector = panel_detector
        self._panel_reading_order_resolver = panel_reading_order_resolver
        self._dialogue_detector = dialogue_detector
        self._text_associator = text_associator
        self._panel_exporter = panel_exporter
        self._result_repository = result_repository
        self._annotator = annotator
        self._image_preprocessor = image_preprocessor
        self._text_reading_order_resolver = text_reading_order_resolver
        self._ocr_engine_factory = ocr_engine_factory
        self._memory_sampler_factory = memory_sampler_factory

    def execute(self, request: SegmentationRequest) -> SegmentationArtifacts:
        run_id = _resolve_run_id(request.run_id)
        started_at = time.perf_counter()
        stem = request.input_path.stem
        runs_parent = request.output_dir / "runs"
        staging_dir = runs_parent / f".staging_{run_id}"
        final_dir = runs_parent / run_id
        if final_dir.exists():
            raise PersistenceError(f"Run directory already exists: {final_dir}")

        peak_py_mb = 0.0
        peak_rss_mb: float | None = None
        rss_method: str | None = None

        try:
            staging_dir.mkdir(parents=True, exist_ok=False)
            if self._memory_sampler_factory is not None:
                sampler = self._memory_sampler_factory()
                with sampler:
                    (
                        loaded_image,
                        detection,
                        exported_panels,
                        dialogue_candidates,
                        associations,
                        engine_metadata,
                        ocr_time_ms,
                    ) = self._run_pipeline(request, staging_dir)
                snapshot = sampler.snapshot
                peak_py_mb = float(snapshot.peak_python_tracked_mb)
                peak_rss_mb = float(snapshot.peak_rss_mb)
                rss_method = str(snapshot.rss_sampling_method)
            else:
                tracing_was_active = tracemalloc.is_tracing()
                if not tracing_was_active:
                    tracemalloc.start()
                else:
                    tracemalloc.reset_peak()
                try:
                    (
                        loaded_image,
                        detection,
                        exported_panels,
                        dialogue_candidates,
                        associations,
                        engine_metadata,
                        ocr_time_ms,
                    ) = self._run_pipeline(request, staging_dir)
                    _, peak_bytes = tracemalloc.get_traced_memory()
                    peak_py_mb = round(peak_bytes / (1024.0 * 1024.0), 2)
                finally:
                    if not tracing_was_active:
                        tracemalloc.stop()

            elapsed_ms = max(round((time.perf_counter() - started_at) * 1000), 0)
            staged_manifest = staging_dir / f"{stem}.segmentation.json"
            staged_annotated = staging_dir / f"{stem}.annotated.png"
            _ensure_safe_target(final_dir / staged_manifest.name, request.input_path)
            _ensure_safe_target(final_dir / staged_annotated.name, request.input_path)

            artifacts_map = {
                "manifest": staged_manifest.name,
                "annotated_image": staged_annotated.name,
            }
            if exported_panels:
                artifacts_map["panels_dir"] = "panels"

            assigned = sum(1 for a in associations if a.status == AssociationStatus.ASSIGNED)
            unassigned = sum(1 for a in associations if a.status == AssociationStatus.UNASSIGNED)
            ambiguous = sum(1 for a in associations if a.status == AssociationStatus.AMBIGUOUS)

            result = SegmentationResult(
                schema_version=SEGMENTATION_SCHEMA_VERSION,
                source=SourceMetadata(
                    filename=loaded_image.filename,
                    width=loaded_image.width,
                    height=loaded_image.height,
                ),
                reading_order=request.reading_order,
                engine=engine_metadata,
                panels=exported_panels,
                dialogue_candidates=dialogue_candidates,
                text_associations=associations,
                warnings=list(detection.warnings),
                metrics=SegmentationMetrics(
                    processing_time_ms=elapsed_ms,
                    peak_memory_mb=peak_py_mb,
                    peak_python_tracked_mb=peak_py_mb,
                    peak_rss_mb=peak_rss_mb,
                    rss_sampling_method=rss_method,
                    panels_detected=len(exported_panels),
                    panels_requiring_review=sum(1 for p in exported_panels if p.requires_review),
                    dialogue_candidates_detected=len(dialogue_candidates),
                    text_regions_detected=len(associations),
                    text_regions_assigned=assigned,
                    text_regions_unassigned=unassigned,
                    text_regions_ambiguous=ambiguous,
                    ocr_executed=request.run_ocr,
                    ocr_processing_time_ms=ocr_time_ms,
                ),
                artifacts=artifacts_map,
            )

            self._result_repository.save(result, staged_manifest)
            self._annotator.render(loaded_image, result, staged_annotated)
            staging_dir.replace(final_dir)
        except Exception:
            if staging_dir.exists():
                shutil.rmtree(staging_dir, ignore_errors=True)
            raise

        panel_paths = [final_dir / p.crop_path for p in exported_panels if p.crop_path is not None]
        return SegmentationArtifacts(
            run_id=run_id,
            result=result,
            bundle_dir=final_dir,
            manifest_path=final_dir / f"{stem}.segmentation.json",
            annotated_image_path=final_dir / f"{stem}.annotated.png",
            panel_paths=panel_paths,
        )

    def _run_pipeline(self, request: SegmentationRequest, staging_dir: Path):
        loaded_image = self._image_reader.read(request.input_path)
        detection = self._panel_detector.detect(loaded_image)
        ordered_panels = self._panel_reading_order_resolver.resolve(
            detection.panels,
            request.reading_order,
        )
        exported_panels = self._panel_exporter.export(loaded_image, ordered_panels, staging_dir)

        dialogue_candidates: list[DialogueCandidate] = []
        if request.detect_dialogue:
            dialogue_candidates = self._dialogue_detector.detect(loaded_image, exported_panels)

        engine_metadata: EngineMetadata | None = None
        text_regions: list[TextRegion] = []
        ocr_time_ms = 0
        if request.run_ocr:
            if (
                self._ocr_engine_factory is None
                or self._image_preprocessor is None
                or self._text_reading_order_resolver is None
                or request.language is None
            ):
                raise ValueError("OCR dependencies and language are required when run_ocr=True.")
            ocr_started = time.perf_counter()
            ocr_engine = self._ocr_engine_factory()
            prepared = self._image_preprocessor.prepare(loaded_image)
            raw_detections = ocr_engine.recognize(
                prepared,
                language=request.language,
                device="cpu",
            )
            transform = prepared.transform
            preliminary: list[TextRegion] = []
            for idx, item in enumerate(raw_detections, start=1):
                text = item.text.strip()
                if not text or len(item.polygon) < 3:
                    continue
                confidence = min(max(float(item.confidence), 0.0), 1.0)
                polygon = normalize_polygon(
                    item.polygon,
                    scale_x=transform.scale_x,
                    scale_y=transform.scale_y,
                    max_width=loaded_image.width,
                    max_height=loaded_image.height,
                    offset_x=transform.offset_x + item.offset_x,
                    offset_y=transform.offset_y + item.offset_y,
                )
                preliminary.append(
                    TextRegion(
                        id=f"region_{idx:03d}",
                        text=text,
                        confidence=round(confidence, 4),
                        polygon=[[x, y] for x, y in polygon],
                        reading_order=idx,
                        type="unclassified",
                        speaker_id=None,
                        requires_review=confidence < request.min_confidence,
                    )
                )
            ordered_regions = self._text_reading_order_resolver.resolve(preliminary)
            text_regions = [
                reg.model_copy(update={"id": f"region_{order:03d}", "reading_order": order})
                for order, reg in enumerate(ordered_regions, start=1)
            ]
            engine_metadata = ocr_engine.metadata(language=request.language, device="cpu")
            ocr_time_ms = round((time.perf_counter() - ocr_started) * 1000)

        associations = self._text_associator.associate(
            exported_panels,
            text_regions,
            dialogue_candidates,
            request.reading_order,
        )

        if request.detect_dialogue and associations:
            next_idx = len(dialogue_candidates) + 1
            panel_map = {panel.id: panel for panel in exported_panels}
            extras: list[DialogueCandidate] = []
            for assoc in associations:
                if assoc.dialogue_candidate_id is not None:
                    continue
                local_bbox: BoundingBox | None = None
                if assoc.panel_id is not None and assoc.panel_id in panel_map:
                    local_bbox = assoc.local_bbox
                extras.append(
                    DialogueCandidate(
                        id=f"dialogue_{next_idx:03d}",
                        bbox=assoc.global_bbox,
                        kind=DialogueCandidateKind.TEXT_WITHOUT_BALLOON,
                        confidence=assoc.confidence,
                        panel_id=assoc.panel_id,
                        local_bbox=local_bbox,
                        requires_review=True,
                        detection_method="ocr_without_balloon",
                    )
                )
                next_idx += 1
            if extras:
                dialogue_candidates = [*dialogue_candidates, *extras]
                associations = self._text_associator.associate(
                    exported_panels,
                    text_regions,
                    dialogue_candidates,
                    request.reading_order,
                )

        return (
            loaded_image,
            detection,
            exported_panels,
            dialogue_candidates,
            associations,
            engine_metadata,
            ocr_time_ms,
        )
