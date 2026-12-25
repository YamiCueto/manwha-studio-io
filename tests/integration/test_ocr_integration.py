from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from manhwa_ocr.application.use_cases import ExtractTextUseCase
from manhwa_ocr.domain.models import ExtractionRequest, OcrResult, SupportedLanguage
from manhwa_ocr.infrastructure.imaging import (
    AdaptiveImagePreprocessor,
    PillowImageAnnotator,
    PillowImageReader,
    TopToBottomLeftToRightResolver,
)
from manhwa_ocr.infrastructure.ocr import PaddleOcrEngine
from manhwa_ocr.infrastructure.persistence import JsonOcrResultRepository

FIXTURES_DIR = Path(__file__).resolve().parent.parent / "fixtures"


def _normalize(text: str) -> str:
    return re.sub(r"\s+", "", text).strip()


def _cer(expected: list[str], detected: list[str]) -> float:
    ref = _normalize("".join(expected))
    hyp = _normalize("".join(detected))
    if not ref:
        return 0.0 if not hyp else 1.0
    prev = list(range(len(hyp) + 1))
    for i, rc in enumerate(ref, start=1):
        curr = [i]
        for j, hc in enumerate(hyp, start=1):
            curr.append(min(curr[j - 1] + 1, prev[j] + 1, prev[j - 1] + (rc != hc)))
        prev = curr
    return prev[-1] / len(ref)


@pytest.fixture(scope="module")
def shared_engine() -> PaddleOcrEngine:
    return PaddleOcrEngine(offline=True)


def _make_use_case(engine: PaddleOcrEngine) -> ExtractTextUseCase:
    return ExtractTextUseCase(
        image_reader=PillowImageReader(),
        preprocessor=AdaptiveImagePreprocessor(),
        ocr_engine=engine,
        reading_order_resolver=TopToBottomLeftToRightResolver(),
        result_repository=JsonOcrResultRepository(),
        image_annotator=PillowImageAnnotator(),
    )


@pytest.mark.integration
@pytest.mark.parametrize(
    ("filename", "language", "expected_texts", "max_cer"),
    [
        (
            "sample_es.png",
            SupportedLanguage.SPANISH,
            [
                "¿Estás listo para entrar al calabozo?",
                "Mañana será nuestra última oportunidad.",
            ],
            0.15,
        ),
        (
            "sample_en.png",
            SupportedLanguage.ENGLISH,
            [
                "We have to leave before sunrise.",
                "The gate is opening right now!",
            ],
            0.10,
        ),
        (
            "sample_korean.webp",
            SupportedLanguage.KOREAN,
            [
                "안녕하세요 만나서 반갑습니다",
                "지금 바로 출발해야 합니다",
            ],
            0.15,
        ),
        (
            "sample_japan.png",
            SupportedLanguage.JAPAN,
            [
                "こんにちは、世界",
                "今すぐ出発しよう",
            ],
            0.15,
        ),
        (
            "sample_tall_manhwa.webp",
            SupportedLanguage.KOREAN,
            [
                "여기는 위험한 곳입니다",
                "조심해서 따라오세요",
                "드디어 출구가 보입니다",
            ],
            0.20,
        ),
    ],
)
def test_real_ocr_extracts_text_across_languages_and_formats(
    tmp_path: Path,
    shared_engine: PaddleOcrEngine,
    filename: str,
    language: SupportedLanguage,
    expected_texts: list[str],
    max_cer: float,
) -> None:
    image_path = FIXTURES_DIR / filename
    assert image_path.exists(), f"Missing fixture: {image_path}"

    use_case = _make_use_case(shared_engine)
    artifacts = use_case.execute(
        ExtractionRequest(
            input_path=image_path,
            output_dir=tmp_path,
            language=language,
            min_confidence=0.80,
            device="cpu",
        )
    )

    assert artifacts.json_path.exists()
    assert artifacts.annotated_image_path.exists()
    parsed = OcrResult.model_validate(json.loads(artifacts.json_path.read_text(encoding="utf-8")))
    assert parsed.metrics.regions_detected >= len(expected_texts)
    assert parsed.engine.model == "PP-OCRv5"
    assert parsed.engine.device == "cpu"
    assert parsed.engine.language == language

    detected = [region.text for region in parsed.regions]
    error_rate = _cer(expected_texts, detected)
    assert error_rate <= max_cer, (
        f"CER {error_rate:.4f} exceeded {max_cer} for {filename}. "
        f"Expected={expected_texts}, Detected={detected}"
    )


@pytest.mark.integration
def test_real_ocr_handles_empty_image_without_text(
    tmp_path: Path, shared_engine: PaddleOcrEngine
) -> None:
    image_path = FIXTURES_DIR / "sample_empty.png"
    assert image_path.exists()

    use_case = _make_use_case(shared_engine)
    artifacts = use_case.execute(
        ExtractionRequest(
            input_path=image_path,
            output_dir=tmp_path,
            language=SupportedLanguage.ENGLISH,
            min_confidence=0.80,
            device="cpu",
        )
    )

    parsed = OcrResult.model_validate(json.loads(artifacts.json_path.read_text(encoding="utf-8")))
    high_confidence_regions = [region for region in parsed.regions if not region.requires_review]
    assert high_confidence_regions == []
    assert all(
        region.type == "unclassified" and region.speaker_id is None for region in parsed.regions
    )
    assert artifacts.annotated_image_path.exists()
