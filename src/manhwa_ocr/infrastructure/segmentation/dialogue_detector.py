from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np

from manhwa_ocr.domain.models import (
    BoundingBox,
    DialogueCandidate,
    DialogueCandidateKind,
    LoadedImage,
    Panel,
)


@dataclass(frozen=True)
class _RawCandidate:
    bbox: BoundingBox
    kind: DialogueCandidateKind
    confidence: float
    panel_id: str | None
    local_bbox: BoundingBox | None
    method: str


class HeuristicDialogueCandidateDetector:
    def __init__(
        self,
        *,
        min_width: int = 36,
        min_height: int = 24,
        min_area: int = 1200,
        max_panel_area_ratio: float = 0.65,
        min_border_support: float = 0.55,
    ) -> None:
        self._min_width = min_width
        self._min_height = min_height
        self._min_area = min_area
        self._max_panel_area_ratio = max_panel_area_ratio
        self._min_border_support = min_border_support

    def detect(self, image: LoadedImage, panels: list[Panel]) -> list[DialogueCandidate]:
        rgb = np.frombuffer(image.pixels, dtype=np.uint8).reshape(
            (image.height, image.width, image.channels)
        )
        gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)

        raw: list[_RawCandidate] = []
        if panels:
            for panel in panels:
                raw.extend(self._detect_in_region(gray, panel.bbox, panel.id))
        else:
            full = BoundingBox(x1=0, y1=0, x2=image.width, y2=image.height)
            raw.extend(self._detect_in_region(gray, full, None))

        consolidated = self._deduplicate(raw)
        consolidated.sort(
            key=lambda item: (
                item.panel_id or "",
                item.bbox.y1,
                item.bbox.x1,
                item.bbox.y2,
                item.bbox.x2,
            )
        )
        return [
            DialogueCandidate(
                id=f"dialogue_{idx:03d}",
                bbox=item.bbox.clamp(image.width, image.height),
                kind=item.kind,
                confidence=round(min(max(item.confidence, 0.0), 1.0), 4),
                panel_id=item.panel_id,
                local_bbox=item.local_bbox,
                requires_review=True,
                detection_method=item.method,
            )
            for idx, item in enumerate(consolidated, start=1)
        ]

    def _detect_in_region(
        self,
        gray: np.ndarray,
        region_bbox: BoundingBox,
        panel_id: str | None,
    ) -> list[_RawCandidate]:
        crop = gray[region_bbox.y1 : region_bbox.y2, region_bbox.x1 : region_bbox.x2]
        rh, rw = crop.shape[:2]
        region_area = rh * rw
        if rw < self._min_width or rh < self._min_height or region_area == 0:
            return []

        blurred = cv2.GaussianBlur(crop, (3, 3), 0)
        edges = cv2.Canny(blurred, 45, 135)
        adaptive = cv2.adaptiveThreshold(
            blurred,
            255,
            cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
            cv2.THRESH_BINARY_INV,
            15,
            7,
        )
        boundary = cv2.bitwise_or(edges, adaptive)
        kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3))
        sealed = cv2.morphologyEx(boundary, cv2.MORPH_CLOSE, kernel)

        contours, hierarchy = cv2.findContours(sealed, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_SIMPLE)
        found: list[_RawCandidate] = []
        if hierarchy is not None:
            for idx, contour in enumerate(contours):
                parent_idx = int(hierarchy[0][idx][3])
                if parent_idx == -1:
                    continue
                candidate = self._evaluate_contour(
                    contour=contour,
                    crop=crop,
                    boundary=sealed,
                    region_bbox=region_bbox,
                    panel_id=panel_id,
                    method="heuristic_ccomp_interior",
                )
                if candidate is not None:
                    found.append(candidate)

        bright_mask = (crop >= 230).astype(np.uint8) * 255
        bright_closed = cv2.morphologyEx(
            bright_mask,
            cv2.MORPH_CLOSE,
            cv2.getStructuringElement(cv2.MORPH_RECT, (5, 5)),
        )
        bright_contours, _ = cv2.findContours(
            bright_closed, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE
        )
        for contour in bright_contours:
            candidate = self._evaluate_contour(
                contour=contour,
                crop=crop,
                boundary=sealed,
                region_bbox=region_bbox,
                panel_id=panel_id,
                method="heuristic_bright_region",
            )
            if candidate is not None:
                found.append(candidate)

        return found

    def _evaluate_contour(
        self,
        *,
        contour: np.ndarray,
        crop: np.ndarray,
        boundary: np.ndarray,
        region_bbox: BoundingBox,
        panel_id: str | None,
        method: str,
    ) -> _RawCandidate | None:
        rh, rw = crop.shape[:2]
        region_area = float(rh * rw)
        x, y, w, h = cv2.boundingRect(contour)
        if w < self._min_width or h < self._min_height:
            return None
        bbox_area = float(w * h)
        if bbox_area < self._min_area:
            return None
        if bbox_area / region_area > self._max_panel_area_ratio:
            return None

        touches_edges = int(x <= 2) + int(y <= 2) + int(x + w >= rw - 2) + int(y + h >= rh - 2)
        if touches_edges >= 3:
            return None

        aspect_ratio = w / float(h)
        if aspect_ratio > 8.5 or aspect_ratio < 0.18:
            return None
        if touches_edges >= 2 and aspect_ratio > 4.0:
            return None

        contour_area = float(cv2.contourArea(contour))
        if contour_area < self._min_area * 0.7:
            return None
        perimeter = float(cv2.arcLength(contour, True))
        if perimeter <= 0.0:
            return None

        hull = cv2.convexHull(contour)
        hull_area = float(cv2.contourArea(hull))
        solidity = contour_area / hull_area if hull_area > 0 else 0.0
        rectangularity = contour_area / bbox_area
        circularity = float(4.0 * np.pi * contour_area / (perimeter * perimeter))

        if solidity < 0.80:
            return None

        interior_mask = np.zeros((h, w), dtype=np.uint8)
        shifted = contour - np.array([[[x, y]]], dtype=contour.dtype)
        cv2.drawContours(interior_mask, [shifted], -1, 255, thickness=cv2.FILLED)
        eroded = cv2.erode(interior_mask, np.ones((3, 3), dtype=np.uint8), iterations=1)
        pixels_mask = eroded > 0 if np.any(eroded > 0) else interior_mask > 0
        roi_pixels = crop[y : y + h, x : x + w][pixels_mask]
        if roi_pixels.size == 0:
            return None

        bright_frac = float((roi_pixels >= 200).mean())
        ink_frac = float((roi_pixels <= 95).mean())
        clean_flat_frac = bright_frac + ink_frac
        median_lum = float(np.median(roi_pixels))
        non_ink = roi_pixels[roi_pixels > 95]
        bg_std = float(non_ink.std()) if non_ink.size > 10 else float(roi_pixels.std())

        is_light_interior = median_lum >= 195.0 and bg_std <= 32.0 and clean_flat_frac >= 0.78
        is_tinted_flat_interior = bg_std <= 20.0 and 120.0 <= median_lum < 215.0
        if not (is_light_interior or is_tinted_flat_interior):
            return None

        border_support = self._contour_border_support(contour, boundary, rw, rh)
        if border_support < self._min_border_support:
            return None

        dark_outline_ratio = self._contour_dark_outline_ratio(contour, crop, rw, rh)
        if not is_light_interior and dark_outline_ratio < 0.65:
            return None
        if is_light_interior and dark_outline_ratio < 0.45:
            return None

        approx = cv2.approxPolyDP(contour, 0.03 * perimeter, True)
        kind = self._classify_kind(
            vertices=len(approx),
            rectangularity=rectangularity,
            circularity=circularity,
            aspect_ratio=aspect_ratio,
            is_tinted=is_tinted_flat_interior and median_lum < 230.0,
        )
        confidence = min(
            0.95,
            0.45
            + 0.25 * border_support
            + 0.20 * solidity
            + 0.10 * (1.0 - min(bg_std, 40.0) / 40.0),
        )
        local_bbox = BoundingBox(x1=x, y1=y, x2=x + w, y2=y + h)
        global_bbox = local_bbox.translate(region_bbox.x1, region_bbox.y1)
        return _RawCandidate(
            bbox=global_bbox,
            kind=kind,
            confidence=confidence,
            panel_id=panel_id,
            local_bbox=local_bbox if panel_id is not None else None,
            method=method,
        )

    @staticmethod
    def _contour_dark_outline_ratio(
        contour: np.ndarray,
        crop: np.ndarray,
        width: int,
        height: int,
    ) -> float:
        ink_mask = (crop <= 70).astype(np.uint8) * 255
        dilated = cv2.dilate(ink_mask, np.ones((7, 7), dtype=np.uint8), iterations=1)
        points = contour.reshape(-1, 2)
        if points.size == 0:
            return 0.0
        xs = np.clip(points[:, 0], 0, width - 1)
        ys = np.clip(points[:, 1], 0, height - 1)
        return float((dilated[ys, xs] > 0).mean())

    @staticmethod
    def _contour_border_support(
        contour: np.ndarray,
        boundary: np.ndarray,
        width: int,
        height: int,
    ) -> float:
        dilated = cv2.dilate(boundary, np.ones((5, 5), dtype=np.uint8), iterations=1)
        points = contour.reshape(-1, 2)
        if points.size == 0:
            return 0.0
        xs = np.clip(points[:, 0], 0, width - 1)
        ys = np.clip(points[:, 1], 0, height - 1)
        return float((dilated[ys, xs] > 0).mean())

    @staticmethod
    def _classify_kind(
        *,
        vertices: int,
        rectangularity: float,
        circularity: float,
        aspect_ratio: float,
        is_tinted: bool,
    ) -> DialogueCandidateKind:
        if rectangularity >= 0.88 and vertices == 4:
            if is_tinted or aspect_ratio >= 2.8:
                return DialogueCandidateKind.NARRATION_BOX
            return DialogueCandidateKind.RECTANGULAR_BALLOON
        if rectangularity < 0.86 and circularity >= 0.35:
            return DialogueCandidateKind.OVAL_BALLOON
        if rectangularity >= 0.88:
            return (
                DialogueCandidateKind.NARRATION_BOX
                if is_tinted
                else DialogueCandidateKind.RECTANGULAR_BALLOON
            )
        return DialogueCandidateKind.OVAL_BALLOON

    @staticmethod
    def _deduplicate(candidates: list[_RawCandidate]) -> list[_RawCandidate]:
        if len(candidates) <= 1:
            return list(candidates)
        ranked = sorted(
            candidates,
            key=lambda item: (item.confidence, -item.bbox.area),
            reverse=True,
        )
        kept: list[_RawCandidate] = []
        for cand in ranked:
            duplicate = False
            for existing in kept:
                if cand.bbox.iou(existing.bbox) >= 0.45:
                    duplicate = True
                    break
                if (
                    cand.bbox.containment_ratio(existing.bbox) >= 0.85
                    or existing.bbox.containment_ratio(cand.bbox) >= 0.85
                ):
                    duplicate = True
                    break
            if not duplicate:
                kept.append(cand)
        return kept
