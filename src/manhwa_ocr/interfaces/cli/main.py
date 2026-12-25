from __future__ import annotations

import argparse
import sys
from pathlib import Path

from manhwa_ocr.application.use_cases import ExtractTextUseCase, SegmentPanelsUseCase
from manhwa_ocr.domain.models import (
    ExtractionRequest,
    InvalidImageError,
    ManhwaOcrError,
    OcrInferenceError,
    PersistenceError,
    ReadingDirection,
    SegmentationRequest,
    SupportedLanguage,
    UnsupportedLanguageError,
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


def _confidence_value(raw: str) -> float:
    try:
        value = float(raw)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("min-confidence must be a number.") from exc
    if not 0.0 <= value <= 1.0:
        raise argparse.ArgumentTypeError("min-confidence must be between 0.0 and 1.0.")
    return value


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="manhwa_ocr",
        description="Local OCR and panel segmentation engine for manga and manhwa.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    extract = subparsers.add_parser(
        "extract",
        help="Extract text regions from an image and export JSON + annotated PNG.",
    )
    extract.add_argument(
        "--input",
        required=True,
        type=Path,
        help="Path to the input PNG, JPEG, or WebP image.",
    )
    extract.add_argument(
        "--lang",
        required=True,
        choices=[lang.value for lang in SupportedLanguage],
        help="OCR recognition language.",
    )
    extract.add_argument(
        "--output",
        required=True,
        type=Path,
        help="Directory where .ocr.json and .annotated.png will be written.",
    )
    extract.add_argument(
        "--min-confidence",
        type=_confidence_value,
        default=0.80,
        help=(
            "Confidence threshold below which regions are flagged requires_review (default: 0.80)."
        ),
    )
    extract.add_argument(
        "--device",
        choices=["cpu"],
        default="cpu",
        help="Inference device (default: cpu).",
    )
    extract.add_argument(
        "--max-side",
        type=int,
        default=None,
        help="Optional maximum side length for downscaling before OCR.",
    )
    extract.add_argument(
        "--offline",
        action="store_true",
        help="Disallow remote model hoster checks and require local cached models.",
    )

    segment = subparsers.add_parser(
        "segment",
        help="Segment panels, detect dialogue candidates, and optionally associate OCR text.",
    )
    segment.add_argument(
        "--input",
        required=True,
        type=Path,
        help="Path to the input PNG, JPEG, or WebP image.",
    )
    segment.add_argument(
        "--output",
        required=True,
        type=Path,
        help="Base output directory where <stem>/ bundle will be written.",
    )
    segment.add_argument(
        "--reading-order",
        choices=[direction.value for direction in ReadingDirection],
        default=ReadingDirection.LTR.value,
        help="Horizontal panel reading order within each row (default: ltr).",
    )
    segment.add_argument(
        "--detect-dialogue",
        action="store_true",
        help="Run heuristic detection of provisional speech balloon and narration candidates.",
    )
    segment.add_argument(
        "--ocr",
        action="store_true",
        help="Run local PaddleOCR and associate recognized text regions with panels.",
    )
    segment.add_argument(
        "--lang",
        choices=[lang.value for lang in SupportedLanguage],
        default=None,
        help="OCR recognition language (required when --ocr is enabled).",
    )
    segment.add_argument(
        "--offline",
        action="store_true",
        help="Require cached local OCR models and disallow remote downloads.",
    )
    segment.add_argument(
        "--min-confidence",
        type=_confidence_value,
        default=0.80,
        help=(
            "Confidence threshold below which OCR regions are flagged requires_review "
            "(default: 0.80)."
        ),
    )
    return parser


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
    )


def _handle_extract(args: argparse.Namespace) -> int:
    request = ExtractionRequest(
        input_path=args.input,
        output_dir=args.output,
        language=SupportedLanguage(args.lang),
        min_confidence=args.min_confidence,
        device=args.device,
    )
    use_case = _build_extract_use_case(max_side=args.max_side, offline=args.offline)
    artifacts = use_case.execute(request)
    review_count = sum(1 for region in artifacts.result.regions if region.requires_review)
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

    request = SegmentationRequest(
        input_path=args.input,
        output_dir=args.output,
        reading_order=ReadingDirection(args.reading_order),
        detect_dialogue=bool(args.detect_dialogue),
        run_ocr=bool(args.ocr),
        language=SupportedLanguage(args.lang) if args.lang is not None else None,
        offline=bool(args.offline),
        min_confidence=args.min_confidence,
    )
    use_case = _build_segment_use_case(offline=request.offline)
    artifacts = use_case.execute(request)
    metrics = artifacts.result.metrics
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
        f"Peak RAM: {metrics.peak_memory_mb:.2f} MB"
    )
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        if args.command == "extract":
            return _handle_extract(args)
        if args.command == "segment":
            return _handle_segment(args)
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
        return 1
    return 1
