from __future__ import annotations

import time
import tracemalloc
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from manhwa_ocr.domain.models import (
    SEGMENTATION_SCHEMA_VERSION,
    AssociationStatus,
    BoundingBox,
    DialogueCandidate,
    DialogueCandidateKind,
    EngineMetadata,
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
    result: SegmentationResult
    bundle_dir: Path
    manifest_path: Path
    annotated_image_path: Path
    panel_paths: list[Path]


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

    def execute(self, request: SegmentationRequest) -> SegmentationArtifacts:
        started_at = time.perf_counter()
        tracing_was_active = tracemalloc.is_tracing()
        if not tracing_was_active:
            tracemalloc.start()
        else:
            tracemalloc.reset_peak()

        try:
            loaded_image = self._image_reader.read(request.input_path)
            detection = self._panel_detector.detect(loaded_image)
            ordered_panels = self._panel_reading_order_resolver.resolve(
                detection.panels,
                request.reading_order,
            )

            stem = request.input_path.stem
            bundle_dir = request.output_dir / stem
            bundle_dir.mkdir(parents=True, exist_ok=True)
            exported_panels = self._panel_exporter.export(loaded_image, ordered_panels, bundle_dir)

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
                    raise ValueError(
                        "OCR dependencies and language are required when run_ocr=True."
                    )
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

            _, peak_bytes = tracemalloc.get_traced_memory()
            peak_memory_mb = round(peak_bytes / (1024.0 * 1024.0), 2)
        finally:
            if not tracing_was_active:
                tracemalloc.stop()

        elapsed_ms = max(round((time.perf_counter() - started_at) * 1000), 0)
        manifest_path = bundle_dir / f"{stem}.segmentation.json"
        annotated_path = bundle_dir / f"{stem}.annotated.png"

        artifacts_map = {
            "manifest": manifest_path.relative_to(bundle_dir).as_posix(),
            "annotated_image": annotated_path.relative_to(bundle_dir).as_posix(),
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
                peak_memory_mb=peak_memory_mb,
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

        self._result_repository.save(result, manifest_path)
        self._annotator.render(loaded_image, result, annotated_path)
        panel_paths = [bundle_dir / p.crop_path for p in exported_panels if p.crop_path is not None]
        return SegmentationArtifacts(
            result=result,
            bundle_dir=bundle_dir,
            manifest_path=manifest_path,
            annotated_image_path=annotated_path,
            panel_paths=panel_paths,
        )
