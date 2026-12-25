from pathlib import Path

import pytest
from pydantic import ValidationError

from manhwa_ocr.domain.models import (
    SEGMENTATION_SCHEMA_VERSION,
    BoundingBox,
    ReadingDirection,
    SegmentationMetrics,
    SegmentationRequest,
    SegmentationResult,
    SourceMetadata,
    SupportedLanguage,
)


def test_bounding_box_xyxy_exclusive_geometry() -> None:
    box = BoundingBox(x1=10, y1=20, x2=110, y2=70)
    assert box.width == 100
    assert box.height == 50
    assert box.area == 5000
    assert box.center_x == 60.0
    assert box.center_y == 45.0

    other = BoundingBox(x1=60, y1=20, x2=160, y2=70)
    assert box.intersection_area(other) == 2500
    assert box.iou(other) == pytest.approx(2500 / 7500)
    assert box.containment_ratio(other) == pytest.approx(0.5)

    assert box.translate(5, -5) == BoundingBox(x1=15, y1=15, x2=115, y2=65)
    assert BoundingBox(x1=0, y1=0, x2=500, y2=500).clamp(200, 100) == BoundingBox(
        x1=0, y1=0, x2=200, y2=100
    )


def test_bounding_box_rejects_inverted_or_zero_size() -> None:
    with pytest.raises(ValidationError):
        BoundingBox(x1=10, y1=10, x2=10, y2=50)
    with pytest.raises(ValidationError):
        BoundingBox(x1=10, y1=60, x2=50, y2=20)
    with pytest.raises(ValidationError):
        BoundingBox(x1=-1, y1=0, x2=10, y2=10)


def test_bounding_box_from_polygon_uses_exclusive_upper_bounds() -> None:
    poly = [[10, 20], [50, 20], [50, 40], [10, 40]]
    assert BoundingBox.from_polygon(poly, max_width=100, max_height=100) == BoundingBox(
        x1=10, y1=20, x2=51, y2=41
    )


def test_segmentation_request_validates_ocr_and_language_pairs(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="language is required"):
        SegmentationRequest(
            input_path=tmp_path / "a.png",
            output_dir=tmp_path,
            run_ocr=True,
            language=None,
        )
    with pytest.raises(ValueError, match="cannot be specified"):
        SegmentationRequest(
            input_path=tmp_path / "a.png",
            output_dir=tmp_path,
            run_ocr=False,
            language=SupportedLanguage.SPANISH,
        )
    with pytest.raises(ValueError, match="min_confidence"):
        SegmentationRequest(
            input_path=tmp_path / "a.png",
            output_dir=tmp_path,
            min_confidence=1.5,
        )


def test_segmentation_result_schema_round_trip() -> None:
    result = SegmentationResult(
        source=SourceMetadata(filename="page.webp", width=800, height=1200),
        reading_order=ReadingDirection.RTL,
        panels=[],
        dialogue_candidates=[],
        text_associations=[],
        warnings=[],
        metrics=SegmentationMetrics(
            processing_time_ms=42,
            peak_memory_mb=12.5,
            panels_detected=0,
            panels_requiring_review=0,
            dialogue_candidates_detected=0,
            text_regions_detected=0,
            text_regions_assigned=0,
            text_regions_unassigned=0,
            text_regions_ambiguous=0,
        ),
        artifacts={"manifest": "page.segmentation.json"},
    )
    assert result.schema_version == SEGMENTATION_SCHEMA_VERSION
    assert SegmentationResult.model_validate(result.model_dump(mode="json")) == result
