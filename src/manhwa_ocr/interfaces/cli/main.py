from __future__ import annotations

import argparse
import sys
from pathlib import Path

from manhwa_ocr.application.use_cases import ExtractTextUseCase
from manhwa_ocr.domain.models import (
    ExtractionRequest,
    InvalidImageError,
    ManhwaOcrError,
    OcrInferenceError,
    PersistenceError,
    SupportedLanguage,
    UnsupportedLanguageError,
)
from manhwa_ocr.infrastructure.imaging import (
    AdaptiveImagePreprocessor,
    PillowImageAnnotator,
    PillowImageReader,
    TopToBottomLeftToRightResolver,
)
from manhwa_ocr.infrastructure.ocr import PaddleOcrEngine
from manhwa_ocr.infrastructure.persistence import JsonOcrResultRepository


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
        description="Local OCR engine for manga, manhwa, and illustration text extraction.",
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
            "Confidence threshold below which regions are flagged requires_review "
            "(default: 0.80)."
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
    return parser


def _build_use_case(*, max_side: int | None, offline: bool) -> ExtractTextUseCase:
    return ExtractTextUseCase(
        image_reader=PillowImageReader(),
        preprocessor=AdaptiveImagePreprocessor(max_side=max_side),
        ocr_engine=PaddleOcrEngine(offline=offline),
        reading_order_resolver=TopToBottomLeftToRightResolver(),
        result_repository=JsonOcrResultRepository(),
        image_annotator=PillowImageAnnotator(),
    )


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command != "extract":
        parser.error(f"Unknown command: {args.command}")

    try:
        request = ExtractionRequest(
            input_path=args.input,
            output_dir=args.output,
            language=SupportedLanguage(args.lang),
            min_confidence=args.min_confidence,
            device=args.device,
        )
        use_case = _build_use_case(max_side=args.max_side, offline=args.offline)
        artifacts = use_case.execute(request)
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

    review_count = sum(1 for region in artifacts.result.regions if region.requires_review)
    print(f"JSON: {artifacts.json_path}")
    print(f"Annotated: {artifacts.annotated_image_path}")
    print(
        f"Regions: {artifacts.result.metrics.regions_detected} "
        f"(requires_review: {review_count}) | "
        f"Time: {artifacts.result.metrics.processing_time_ms} ms"
    )
    return 0
