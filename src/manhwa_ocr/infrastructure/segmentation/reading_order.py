from __future__ import annotations

from manhwa_ocr.domain.models import Panel, ReadingDirection


class DefaultPanelReadingOrderResolver:
    def __init__(self, row_overlap_ratio: float = 0.35) -> None:
        if not 0.0 < row_overlap_ratio <= 1.0:
            raise ValueError("row_overlap_ratio must be in (0.0, 1.0].")
        self._row_overlap_ratio = row_overlap_ratio

    def resolve(self, panels: list[Panel], direction: ReadingDirection) -> list[Panel]:
        if not panels:
            return []

        sorted_initial = sorted(
            panels,
            key=lambda p: (p.bbox.center_y, p.bbox.y1, p.bbox.x1, p.bbox.y2, p.bbox.x2),
        )
        rows: list[list[Panel]] = []
        row_spans: list[tuple[int, int]] = []

        for panel in sorted_initial:
            placed = False
            for idx, (r_y1, r_y2) in enumerate(row_spans):
                overlap = max(0, min(r_y2, panel.bbox.y2) - max(r_y1, panel.bbox.y1))
                min_h = max(1, min(r_y2 - r_y1, panel.bbox.height))
                if overlap / float(min_h) >= self._row_overlap_ratio:
                    rows[idx].append(panel)
                    row_spans[idx] = (min(r_y1, panel.bbox.y1), max(r_y2, panel.bbox.y2))
                    placed = True
                    break
            if not placed:
                rows.append([panel])
                row_spans.append((panel.bbox.y1, panel.bbox.y2))

        ordered: list[Panel] = []
        for row_idx in sorted(
            range(len(rows)),
            key=lambda i: (row_spans[i][0], row_spans[i][1]),
        ):
            row = rows[row_idx]
            if direction == ReadingDirection.RTL:
                row_sorted = sorted(
                    row,
                    key=lambda p: (-p.bbox.x2, p.bbox.y1, p.bbox.x1, p.bbox.y2),
                )
            else:
                row_sorted = sorted(
                    row,
                    key=lambda p: (p.bbox.x1, p.bbox.y1, p.bbox.x2, p.bbox.y2),
                )
            ordered.extend(row_sorted)

        return [
            panel.model_copy(update={"id": f"panel_{order:03d}", "reading_order": order})
            for order, panel in enumerate(ordered, start=1)
        ]
