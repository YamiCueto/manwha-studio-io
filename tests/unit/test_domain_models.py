import pytest
from pydantic import ValidationError

from manhwa_ocr.domain.models import (
    ExtractionRequest,
    OcrResult,
    SupportedLanguage,
    TextRegion,
    normalize_polygon,
)


def test_normalize_polygon_maps_scaled_and_offset_coordinates_back_to_original() -> None:
    polygon = [(50.0, 100.0), (150.0, 100.0), (150.0, 140.0), (50.0, 140.0)]
    normalized = normalize_polygon(
        polygon,
        scale_x=0.5,
        scale_y=0.5,
        max_width=690,
        max_height=2644,
        offset_x=0.0,
        offset_y=200.0,
    )
    assert normalized == [(100, 600), (300, 600), (300, 680), (100, 680)]


def test_normalize_polygon_clamps_to_image_bounds() -> None:
    polygon = [(-20.0, -5.0), (999.0, 500.0), (50.0, 20.0)]
    normalized = normalize_polygon(
        polygon,
        scale_x=1.0,
        scale_y=1.0,
        max_width=100,
        max_height=200,
    )
    assert normalized == [(0, 0), (99, 199), (50, 20)]


def test_normalize_polygon_rejects_invalid_scale() -> None:
    with pytest.raises(ValueError, match="Scale factors"):
        normalize_polygon([(0.0, 0.0)], scale_x=0.0, scale_y=1.0, max_width=100, max_height=100)


def test_text_region_validates_bounds_and_polygon_shape() -> None:
    region = TextRegion(
        id="region_001",
        text="안녕하세요",
        confidence=0.97,
        polygon=[[10, 20], [100, 20], [100, 60], [10, 60]],
        reading_order=1,
        requires_review=False,
    )
    assert region.type == "unclassified"
    assert region.speaker_id is None

    with pytest.raises(ValidationError):
        TextRegion(
            id="bad_id",
            text="hi",
            confidence=0.5,
            polygon=[[0, 0], [10, 0], [10, 10]],
            reading_order=1,
            requires_review=True,
        )

    with pytest.raises(ValidationError):
        TextRegion(
            id="region_001",
            text="hi",
            confidence=1.5,
            polygon=[[0, 0], [10, 0], [10, 10]],
            reading_order=1,
            requires_review=False,
        )

    with pytest.raises(ValidationError):
        TextRegion(
            id="region_001",
            text="hi",
            confidence=0.8,
            polygon=[[-1, 0], [10, 0], [10, 10]],
            reading_order=1,
            requires_review=False,
        )


def test_extraction_request_validates_confidence_and_device(tmp_path) -> None:
    with pytest.raises(ValueError, match="min_confidence"):
        ExtractionRequest(
            input_path=tmp_path / "a.png",
            output_dir=tmp_path,
            language=SupportedLanguage.SPANISH,
            min_confidence=1.2,
        )
    with pytest.raises(ValueError, match="cpu"):
        ExtractionRequest(
            input_path=tmp_path / "a.png",
            output_dir=tmp_path,
            language=SupportedLanguage.SPANISH,
            device="cuda",
        )


def test_ocr_result_round_trips_unicode_json() -> None:
    raw = {
        "schema_version": "1.0.0",
        "source": {"filename": "test.webp", "width": 690, "height": 2644},
        "engine": {
            "name": "PaddleOCR",
            "model": "PP-OCRv5",
            "device": "cpu",
            "language": "korean",
        },
        "regions": [
            {
                "id": "region_001",
                "text": "안녕하세요 ¿Mañana? こんにちは",
                "confidence": 0.91,
                "polygon": [[10, 20], [200, 20], [200, 80], [10, 80]],
                "reading_order": 1,
                "type": "unclassified",
                "speaker_id": None,
                "requires_review": False,
            }
        ],
        "metrics": {"processing_time_ms": 120, "regions_detected": 1},
    }
    model = OcrResult.model_validate(raw)
    assert model.regions[0].text == "안녕하세요 ¿Mañana? こんにちは"
    assert model.model_dump(mode="json") == raw
