from __future__ import annotations

from dataclasses import dataclass

from manhwa_ocr.domain.models import TextRegion


@dataclass(frozen=True)
class _RegionBounds:
    region: TextRegion
    min_x: int
    min_y: int
    max_y: int
    center_y: float
    height: float


def _compute_bounds(region: TextRegion) -> _RegionBounds:
    xs = [point[0] for point in region.polygon]
    ys = [point[1] for point in region.polygon]
    min_y = min(ys)
    max_y = max(ys)
    height = float(max(max_y - min_y, 1))
    return _RegionBounds(
        region=region,
        min_x=min(xs),
        min_y=min_y,
        max_y=max_y,
        center_y=(min_y + max_y) / 2.0,
        height=height,
    )


class TopToBottomLeftToRightResolver:
    def __init__(self, row_overlap_ratio: float = 0.5) -> None:
        if not 0.0 < row_overlap_ratio <= 1.0:
            raise ValueError("row_overlap_ratio must be in (0.0, 1.0].")
        self._row_overlap_ratio = row_overlap_ratio

    def resolve(self, regions: list[TextRegion]) -> list[TextRegion]:
        if len(regions) <= 1:
            return list(regions)

        bounded = sorted(
            (_compute_bounds(region) for region in regions),
            key=lambda item: (item.center_y, item.min_x),
        )

        rows: list[list[_RegionBounds]] = []
        row_centers: list[float] = []
        row_heights: list[float] = []

        for item in bounded:
            placed = False
            for idx in range(len(rows) - 1, -1, -1):
                tolerance = max(row_heights[idx], item.height) * self._row_overlap_ratio
                if abs(item.center_y - row_centers[idx]) <= tolerance:
                    rows[idx].append(item)
                    count = len(rows[idx])
                    row_centers[idx] = sum(entry.center_y for entry in rows[idx]) / count
                    row_heights[idx] = max(entry.height for entry in rows[idx])
                    placed = True
                    break
            if not placed:
                rows.append([item])
                row_centers.append(item.center_y)
                row_heights.append(item.height)

        ordered: list[TextRegion] = []
        for row_idx in sorted(range(len(rows)), key=lambda i: row_centers[i]):
            for entry in sorted(rows[row_idx], key=lambda item: (item.min_x, item.min_y)):
                ordered.append(entry.region)
        return ordered
