from manhwa_ocr.domain.models import RawTextDetection
from manhwa_ocr.infrastructure.ocr import compute_vertical_tiles, deduplicate_detections


def test_compute_vertical_tiles_single_tile_for_short_image() -> None:
    tiles = compute_vertical_tiles(height=800, tile_height=1400, overlap=180)
    assert len(tiles) == 1
    assert (tiles[0].y_start, tiles[0].y_end) == (0, 800)


def test_compute_vertical_tiles_overlaps_tall_strip_completely() -> None:
    tiles = compute_vertical_tiles(height=2800, tile_height=1400, overlap=180)
    assert tiles[0].y_start == 0
    assert tiles[-1].y_end == 2800
    for prev, curr in zip(tiles, tiles[1:], strict=False):
        assert curr.y_start < prev.y_end
        assert prev.y_end - curr.y_start == 180 or curr.y_end == 2800


def test_deduplicate_detections_keeps_highest_confidence_overlap() -> None:
    low = RawTextDetection(
        text="hello",
        confidence=0.72,
        polygon=[(10.0, 20.0), (110.0, 20.0), (110.0, 60.0), (10.0, 60.0)],
        offset_y=1200.0,
    )
    high = RawTextDetection(
        text="hello",
        confidence=0.95,
        polygon=[(12.0, 1220.0), (112.0, 1220.0), (112.0, 1260.0), (12.0, 1260.0)],
        offset_y=0.0,
    )
    distinct = RawTextDetection(
        text="world",
        confidence=0.90,
        polygon=[(10.0, 200.0), (110.0, 200.0), (110.0, 240.0), (10.0, 240.0)],
        offset_y=1200.0,
    )
    result = deduplicate_detections([low, high, distinct], iou_threshold=0.5)
    assert len(result) == 2
    assert {d.confidence for d in result} == {0.95, 0.90}
