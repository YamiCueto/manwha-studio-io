from manhwa_ocr.domain.models import TextRegion
from manhwa_ocr.infrastructure.imaging import TopToBottomLeftToRightResolver


def _region(idx: int, text: str, x1: int, y1: int, x2: int, y2: int) -> TextRegion:
    return TextRegion(
        id=f"region_{idx:03d}",
        text=text,
        confidence=0.95,
        polygon=[[x1, y1], [x2, y1], [x2, y2], [x1, y2]],
        reading_order=idx,
        requires_review=False,
    )


def test_orders_top_to_bottom_then_left_to_right_for_same_row() -> None:
    regions = [
        _region(1, "bottom-right", 400, 300, 600, 340),
        _region(2, "top-right", 420, 65, 620, 105),
        _region(3, "bottom-left", 50, 295, 220, 335),
        _region(4, "top-left", 40, 60, 240, 100),
    ]
    ordered = TopToBottomLeftToRightResolver().resolve(regions)
    assert [r.text for r in ordered] == ["top-left", "top-right", "bottom-left", "bottom-right"]


def test_handles_empty_and_single_region() -> None:
    resolver = TopToBottomLeftToRightResolver()
    assert resolver.resolve([]) == []
    single = [_region(1, "only", 10, 10, 80, 40)]
    assert [r.text for r in resolver.resolve(single)] == ["only"]
