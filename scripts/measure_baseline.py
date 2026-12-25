from __future__ import annotations

import json
import re
import time
from pathlib import Path

from manhwa_ocr.application.use_cases import ExtractTextUseCase
from manhwa_ocr.domain.models import ExtractionRequest, SupportedLanguage
from manhwa_ocr.infrastructure.imaging import (
    AdaptiveImagePreprocessor,
    PillowImageAnnotator,
    PillowImageReader,
    TopToBottomLeftToRightResolver,
)
from manhwa_ocr.infrastructure.ocr import PaddleOcrEngine
from manhwa_ocr.infrastructure.persistence import JsonOcrResultRepository

ROOT = Path(__file__).resolve().parent.parent
FIXTURES_DIR = ROOT / "tests" / "fixtures"
DEFAULT_OUTPUT_DIR = ROOT / "workspace" / "output" / "baseline"


def _normalize_text(text: str) -> str:
    return re.sub(r"\s+", "", text).strip()


def levenshtein_distance(reference: str, hypothesis: str) -> int:
    if reference == hypothesis:
        return 0
    if not reference:
        return len(hypothesis)
    if not hypothesis:
        return len(reference)
    previous = list(range(len(hypothesis) + 1))
    for i, ref_char in enumerate(reference, start=1):
        current = [i]
        for j, hyp_char in enumerate(hypothesis, start=1):
            cost = 0 if ref_char == hyp_char else 1
            current.append(
                min(
                    current[j - 1] + 1,
                    previous[j] + 1,
                    previous[j - 1] + cost,
                )
            )
        previous = current
    return previous[-1]


def compute_cer(expected_texts: list[str], detected_texts: list[str]) -> float:
    reference = _normalize_text("".join(expected_texts))
    hypothesis = _normalize_text("".join(detected_texts))
    if not reference:
        return 0.0 if not hypothesis else 1.0
    return levenshtein_distance(reference, hypothesis) / len(reference)


def run_baseline(output_dir: Path = DEFAULT_OUTPUT_DIR, offline: bool = False) -> list[dict]:
    manifest = json.loads((FIXTURES_DIR / "manifest.json").read_text(encoding="utf-8"))
    engine = PaddleOcrEngine(offline=offline)
    use_case = ExtractTextUseCase(
        image_reader=PillowImageReader(),
        preprocessor=AdaptiveImagePreprocessor(),
        ocr_engine=engine,
        reading_order_resolver=TopToBottomLeftToRightResolver(),
        result_repository=JsonOcrResultRepository(),
        image_annotator=PillowImageAnnotator(),
    )

    records: list[dict] = []
    for entry in manifest:
        input_path = FIXTURES_DIR / entry["filename"]
        t0 = time.perf_counter()
        artifacts = use_case.execute(
            ExtractionRequest(
                input_path=input_path,
                output_dir=output_dir,
                language=SupportedLanguage(entry["language"]),
                min_confidence=0.80,
                device="cpu",
            )
        )
        wall_ms = round((time.perf_counter() - t0) * 1000)
        detected = [region.text for region in artifacts.result.regions]
        cer = compute_cer(entry["expected_texts"], detected)
        avg_conf = (
            sum(region.confidence for region in artifacts.result.regions) / len(detected)
            if detected
            else None
        )
        records.append(
            {
                "filename": entry["filename"],
                "language": entry["language"],
                "size": f"{entry['width']}x{entry['height']}",
                "expected_texts": entry["expected_texts"],
                "detected_texts": detected,
                "regions_detected": artifacts.result.metrics.regions_detected,
                "avg_confidence": round(avg_conf, 4) if avg_conf is not None else None,
                "cer": round(cer, 4),
                "processing_time_ms": artifacts.result.metrics.processing_time_ms,
                "wall_time_ms": wall_ms,
                "offline": offline,
                "json_path": str(artifacts.json_path.relative_to(ROOT)),
                "annotated_path": str(artifacts.annotated_image_path.relative_to(ROOT)),
            }
        )

    output_dir.mkdir(parents=True, exist_ok=True)
    summary_path = output_dir / "baseline_metrics.json"
    summary_path.write_text(
        json.dumps(records, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return records


if __name__ == "__main__":
    results = run_baseline()
    for row in results:
        print(
            f"{row['filename']} | lang={row['language']} | "
            f"regions={row['regions_detected']} | CER={row['cer']:.4f} | "
            f"conf={row['avg_confidence']} | time={row['processing_time_ms']} ms"
        )
