from __future__ import annotations

import math

from manhwa_ocr.domain.models import (
    AssociationStatus,
    BoundingBox,
    DialogueCandidate,
    Panel,
    PanelTextAssociation,
    ReadingDirection,
    TextRegion,
)


class GeometricTextRegionAssociator:
    def __init__(
        self,
        *,
        min_overlap_ratio: float = 0.25,
        ambiguous_second_ratio: float = 0.50,
        ambiguous_min_second_overlap: float = 0.20,
        dialogue_overlap_threshold: float = 0.30,
    ) -> None:
        self._min_overlap_ratio = min_overlap_ratio
        self._ambiguous_second_ratio = ambiguous_second_ratio
        self._ambiguous_min_second_overlap = ambiguous_min_second_overlap
        self._dialogue_overlap_threshold = dialogue_overlap_threshold

    def associate(
        self,
        panels: list[Panel],
        regions: list[TextRegion],
        dialogue_candidates: list[DialogueCandidate],
        direction: ReadingDirection,
    ) -> list[PanelTextAssociation]:
        if not regions:
            return []

        panel_order_map = {panel.id: panel.reading_order for panel in panels}
        panel_map = {panel.id: panel for panel in panels}
        max_w = max(
            [p.bbox.x2 for p in panels] + [max(pt[0] for pt in r.polygon) + 1 for r in regions]
        )
        max_h = max(
            [p.bbox.y2 for p in panels] + [max(pt[1] for pt in r.polygon) + 1 for r in regions]
        )

        preliminary: list[PanelTextAssociation] = []
        for region in regions:
            global_bbox = BoundingBox.from_polygon(region.polygon, max_w, max_h)
            scored: list[tuple[float, float, int, Panel]] = []
            for panel in panels:
                overlap = global_bbox.containment_ratio(panel.bbox)
                if overlap > 0.0:
                    dist = math.hypot(
                        global_bbox.center_x - panel.bbox.center_x,
                        global_bbox.center_y - panel.bbox.center_y,
                    )
                    scored.append((overlap, -dist, -panel.reading_order, panel))
            scored.sort(reverse=True)

            if not scored or scored[0][0] < self._min_overlap_ratio:
                dialogue_id = self._match_dialogue(global_bbox, None, dialogue_candidates)
                preliminary.append(
                    PanelTextAssociation(
                        region_id=region.id,
                        text=region.text,
                        confidence=region.confidence,
                        global_bbox=global_bbox,
                        polygon=region.polygon,
                        panel_id=None,
                        local_bbox=None,
                        local_polygon=None,
                        dialogue_candidate_id=dialogue_id,
                        status=AssociationStatus.UNASSIGNED,
                        reading_order=region.reading_order,
                        overlap_ratio=round(scored[0][0], 4) if scored else 0.0,
                        requires_review=True,
                        candidate_panel_ids=[],
                    )
                )
                continue

            best_overlap, _, _, best_panel = scored[0]
            significant = [
                entry[3].id for entry in scored if entry[0] >= self._ambiguous_min_second_overlap
            ]
            is_ambiguous = False
            if len(scored) >= 2:
                second_overlap = scored[1][0]
                if (
                    second_overlap >= self._ambiguous_min_second_overlap
                    and second_overlap / best_overlap >= self._ambiguous_second_ratio
                ) or (best_overlap < 0.70 and second_overlap > 0.0):
                    is_ambiguous = True

            local_bbox = self._to_local_bbox(global_bbox, best_panel.bbox)
            local_polygon = self._to_local_polygon(region.polygon, best_panel.bbox)
            dialogue_id = self._match_dialogue(global_bbox, best_panel.id, dialogue_candidates)
            preliminary.append(
                PanelTextAssociation(
                    region_id=region.id,
                    text=region.text,
                    confidence=region.confidence,
                    global_bbox=global_bbox,
                    polygon=region.polygon,
                    panel_id=best_panel.id,
                    local_bbox=local_bbox,
                    local_polygon=local_polygon,
                    dialogue_candidate_id=dialogue_id,
                    status=AssociationStatus.AMBIGUOUS
                    if is_ambiguous
                    else AssociationStatus.ASSIGNED,
                    reading_order=region.reading_order,
                    overlap_ratio=round(best_overlap, 4),
                    requires_review=is_ambiguous or region.requires_review,
                    candidate_panel_ids=significant if is_ambiguous else [best_panel.id],
                )
            )

        def sort_key(item: PanelTextAssociation) -> tuple[int, int, int, int, str]:
            if item.panel_id is not None and item.panel_id in panel_order_map:
                p_order = panel_order_map[item.panel_id]
                panel_w = panel_map[item.panel_id].bbox.width
            else:
                p_order = 10**9
                panel_w = max_w
            x_key = (
                (panel_w - item.local_bbox.x2)
                if (direction == ReadingDirection.RTL and item.local_bbox is not None)
                else (item.global_bbox.x1 if item.local_bbox is None else item.local_bbox.x1)
            )
            return (p_order, item.global_bbox.y1, x_key, item.reading_order, item.region_id)

        preliminary.sort(key=sort_key)
        return [
            item.model_copy(update={"reading_order": order})
            for order, item in enumerate(preliminary, start=1)
        ]

    @staticmethod
    def _to_local_bbox(global_bbox: BoundingBox, panel_bbox: BoundingBox) -> BoundingBox:
        lx1 = max(0, global_bbox.x1 - panel_bbox.x1)
        ly1 = max(0, global_bbox.y1 - panel_bbox.y1)
        lx2 = min(panel_bbox.width, max(lx1 + 1, global_bbox.x2 - panel_bbox.x1))
        ly2 = min(panel_bbox.height, max(ly1 + 1, global_bbox.y2 - panel_bbox.y1))
        return BoundingBox(x1=lx1, y1=ly1, x2=lx2, y2=ly2)

    @staticmethod
    def _to_local_polygon(polygon: list[list[int]], panel_bbox: BoundingBox) -> list[list[int]]:
        local_points: list[list[int]] = []
        for x, y in polygon:
            lx = min(max(int(x) - panel_bbox.x1, 0), panel_bbox.width)
            ly = min(max(int(y) - panel_bbox.y1, 0), panel_bbox.height)
            local_points.append([lx, ly])
        return local_points

    def _match_dialogue(
        self,
        text_bbox: BoundingBox,
        panel_id: str | None,
        candidates: list[DialogueCandidate],
    ) -> str | None:
        best_score = 0.0
        best_id: str | None = None
        for cand in candidates:
            if panel_id is not None and cand.panel_id is not None and cand.panel_id != panel_id:
                continue
            score = text_bbox.containment_ratio(cand.bbox)
            if score >= self._dialogue_overlap_threshold and score > best_score:
                best_score = score
                best_id = cand.id
        return best_id
