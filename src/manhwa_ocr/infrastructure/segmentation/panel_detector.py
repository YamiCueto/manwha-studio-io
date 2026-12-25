from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np

from manhwa_ocr.domain.models import BoundingBox, LoadedImage, Panel, PanelDetectionResult


@dataclass(frozen=True)
class _CandidateBox:
    bbox: BoundingBox
    confidence: float
    method: str
    has_clear_border: bool
    requires_review: bool


class OpenCvPanelDetector:
    def __init__(
        self,
        *,
        min_panel_width: int = 48,
        min_panel_height: int = 48,
        min_panel_area: int = 2500,
        min_gutter_size: int = 6,
        bg_tolerance: float = 18.0,
        gutter_coverage: float = 0.965,
        gutter_std_limit: float = 18.0,
        border_support_threshold: float = 0.72,
    ) -> None:
        self._min_panel_width = min_panel_width
        self._min_panel_height = min_panel_height
        self._min_panel_area = min_panel_area
        self._min_gutter_size = min_gutter_size
        self._bg_tolerance = bg_tolerance
        self._gutter_coverage = gutter_coverage
        self._gutter_std_limit = gutter_std_limit
        self._border_support_threshold = border_support_threshold

    def detect(self, image: LoadedImage) -> PanelDetectionResult:
        rgb = np.frombuffer(image.pixels, dtype=np.uint8).reshape(
            (image.height, image.width, image.channels)
        )
        gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)

        if float(gray.std()) < 3.0 and int(gray.max()) - int(gray.min()) < 15:
            return PanelDetectionResult(
                panels=[],
                image_width=image.width,
                image_height=image.height,
                is_ambiguous=False,
                warnings=["No panel content detected in image."],
            )

        bg_value = self._estimate_background_value(gray)
        edges = cv2.Canny(gray, 40, 120)
        raw_boxes: list[_CandidateBox] = []
        warnings: list[str] = []
        self._split_region(
            gray=gray,
            edges=edges,
            bg_value=bg_value,
            region=(0, 0, image.width, image.height),
            depth=0,
            out=raw_boxes,
            warnings=warnings,
        )

        consolidated = self._consolidate_candidates(raw_boxes)
        is_ambiguous = bool(warnings) or any(item.requires_review for item in consolidated)
        panels = [
            Panel(
                id=f"panel_{idx:03d}",
                bbox=item.bbox.clamp(image.width, image.height),
                reading_order=idx,
                confidence=round(min(max(item.confidence, 0.0), 1.0), 4),
                detection_method=item.method,
                has_clear_border=item.has_clear_border,
                requires_review=item.requires_review,
            )
            for idx, item in enumerate(consolidated, start=1)
        ]

        if not panels:
            warnings.append("No valid panel regions exceeded minimum size thresholds.")

        return PanelDetectionResult(
            panels=panels,
            image_width=image.width,
            image_height=image.height,
            is_ambiguous=is_ambiguous,
            warnings=warnings,
        )

    @staticmethod
    def _estimate_background_value(gray: np.ndarray) -> float:
        border_h = min(6, max(1, gray.shape[0] // 20))
        border_w = min(6, max(1, gray.shape[1] // 20))
        samples = np.concatenate(
            [
                gray[:border_h, :].ravel(),
                gray[-border_h:, :].ravel(),
                gray[:, :border_w].ravel(),
                gray[:, -border_w:].ravel(),
            ]
        )
        median_border = float(np.median(samples))
        if median_border >= 210.0:
            return 255.0
        if median_border <= 45.0:
            return 0.0
        row_stds = gray.std(axis=1)
        quiet_mask = row_stds <= np.percentile(row_stds, 15)
        if np.any(quiet_mask):
            quiet_median = float(np.median(gray[quiet_mask, :]))
            if quiet_median >= 210.0:
                return 255.0
            if quiet_median <= 45.0:
                return 0.0
            return quiet_median
        return median_border

    def _find_segments(
        self,
        sub_gray: np.ndarray,
        bg_value: float,
        axis: int,
    ) -> list[tuple[int, int]]:
        length = sub_gray.shape[0 if axis == 1 else 1]
        if length < self._min_gutter_size * 2:
            return [(0, length)]

        diff = np.abs(sub_gray.astype(np.float32) - bg_value)
        bg_ratio = (diff <= self._bg_tolerance).mean(axis=axis)
        spread = sub_gray.std(axis=axis)
        is_gutter = (bg_ratio >= self._gutter_coverage) & (spread <= self._gutter_std_limit)

        gutter_runs = self._true_runs(is_gutter, self._min_gutter_size)
        if not gutter_runs:
            return [(0, length)]

        segments: list[tuple[int, int]] = []
        cursor = 0
        for g_start, g_end in gutter_runs:
            if g_start > cursor:
                segments.append((cursor, g_start))
            cursor = g_end
        if cursor < length:
            segments.append((cursor, length))
        return segments

    @staticmethod
    def _true_runs(mask: np.ndarray, min_length: int) -> list[tuple[int, int]]:
        runs: list[tuple[int, int]] = []
        start: int | None = None
        for idx, value in enumerate(mask):
            if value and start is None:
                start = idx
            elif not value and start is not None:
                if idx - start >= min_length:
                    runs.append((start, idx))
                start = None
        if start is not None and len(mask) - start >= min_length:
            runs.append((start, len(mask)))
        return runs

    def _split_region(
        self,
        *,
        gray: np.ndarray,
        edges: np.ndarray,
        bg_value: float,
        region: tuple[int, int, int, int],
        depth: int,
        out: list[_CandidateBox],
        warnings: list[str],
    ) -> None:
        rx1, ry1, rx2, ry2 = region
        rw = rx2 - rx1
        rh = ry2 - ry1
        if rw < self._min_panel_width or rh < self._min_panel_height:
            return

        sub_gray = gray[ry1:ry2, rx1:rx2]
        if float(sub_gray.std()) < 3.0 and (
            float(np.abs(sub_gray.astype(np.float32) - bg_value).mean()) < 4.0
        ):
            return

        if depth < 4:
            h_segments = self._find_segments(sub_gray, bg_value, axis=1)
            if len(h_segments) > 1 or (
                h_segments and (h_segments[0][0] > 0 or h_segments[0][1] < rh)
            ):
                for s_y1, s_y2 in h_segments:
                    self._split_region(
                        gray=gray,
                        edges=edges,
                        bg_value=bg_value,
                        region=(rx1, ry1 + s_y1, rx2, ry1 + s_y2),
                        depth=depth + 1,
                        out=out,
                        warnings=warnings,
                    )
                return

            v_segments = self._find_segments(sub_gray, bg_value, axis=0)
            if len(v_segments) > 1 or (
                v_segments and (v_segments[0][0] > 0 or v_segments[0][1] < rw)
            ):
                for s_x1, s_x2 in v_segments:
                    self._split_region(
                        gray=gray,
                        edges=edges,
                        bg_value=bg_value,
                        region=(rx1 + s_x1, ry1, rx1 + s_x2, ry2),
                        depth=depth + 1,
                        out=out,
                        warnings=warnings,
                    )
                return

        sub_edges = edges[ry1:ry2, rx1:rx2]
        components = self._extract_components(sub_gray, sub_edges, bg_value, rx1, ry1, warnings)
        if components:
            out.extend(components)
            return

        tight = self._tighten_region(sub_gray, sub_edges, bg_value, rx1, ry1)
        if tight is None:
            return
        border_score = self._measure_border_support(gray, edges, bg_value, tight)
        has_clear_border = border_score >= self._border_support_threshold
        ambiguous_internal = self._has_ambiguous_internal_divider(
            gray[tight.y1 : tight.y2, tight.x1 : tight.x2], bg_value
        )
        if ambiguous_internal:
            warnings.append(
                f"Ambiguous internal transition detected inside "
                f"({tight.x1},{tight.y1},{tight.x2},{tight.y2})."
            )
        if has_clear_border and not ambiguous_internal:
            confidence = 0.94
            method = "gutter_projection+border_fit"
            requires_review = False
        elif not ambiguous_internal and depth > 0:
            confidence = 0.78
            method = "gutter_projection+frameless"
            requires_review = True
        else:
            confidence = 0.58 if ambiguous_internal else 0.65
            method = "content_region+ambiguous"
            requires_review = True
        out.append(
            _CandidateBox(
                bbox=tight,
                confidence=confidence,
                method=method,
                has_clear_border=has_clear_border,
                requires_review=requires_review,
            )
        )

    def _extract_components(
        self,
        sub_gray: np.ndarray,
        sub_edges: np.ndarray,
        bg_value: float,
        offset_x: int,
        offset_y: int,
        warnings: list[str],
    ) -> list[_CandidateBox]:
        diff = np.abs(sub_gray.astype(np.float32) - bg_value)
        fg_mask = (diff > self._bg_tolerance).astype(np.uint8) * 255
        if sub_gray.size > 0 and float((fg_mask > 0).mean()) > 0.92:
            return []

        kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (3, 3))
        closed = cv2.morphologyEx(fg_mask, cv2.MORPH_CLOSE, kernel)
        contours, _ = cv2.findContours(closed, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

        band_area = sub_gray.shape[0] * sub_gray.shape[1]
        min_comp_area = max(self._min_panel_area, int(band_area * 0.03))
        candidates: list[_CandidateBox] = []
        for contour in contours:
            x, y, w, h = cv2.boundingRect(contour)
            if w < self._min_panel_width or h < self._min_panel_height:
                continue
            if w * h < min_comp_area:
                continue
            contour_area = float(cv2.contourArea(contour))
            rectangularity = contour_area / float(w * h) if w * h > 0 else 0.0
            bbox = BoundingBox(
                x1=offset_x + x,
                y1=offset_y + y,
                x2=offset_x + x + w,
                y2=offset_y + y + h,
            )
            crop_gray = sub_gray[y : y + h, x : x + w]
            crop_edges = sub_edges[y : y + h, x : x + w]
            border_score = self._measure_border_support_local(crop_gray, crop_edges, bg_value)
            has_clear_border = border_score >= self._border_support_threshold and (
                rectangularity >= 0.85
            )
            confidence = 0.92 if has_clear_border else (0.72 if rectangularity >= 0.70 else 0.56)
            candidates.append(
                _CandidateBox(
                    bbox=bbox,
                    confidence=confidence,
                    method="contour_component+morph" if has_clear_border else "contour_frameless",
                    has_clear_border=has_clear_border,
                    requires_review=not has_clear_border,
                )
            )

        if len(candidates) <= 1:
            return []

        valid_non_overlapping: list[_CandidateBox] = []
        for cand in sorted(candidates, key=lambda item: item.bbox.area, reverse=True):
            if any(
                cand.bbox.containment_ratio(existing.bbox) > 0.35
                for existing in valid_non_overlapping
            ):
                continue
            valid_non_overlapping.append(cand)

        if len(valid_non_overlapping) <= 1:
            return []
        if any(not item.has_clear_border for item in valid_non_overlapping):
            warnings.append("Detected frameless or irregular panel components inside shared band.")
        return valid_non_overlapping

    def _tighten_region(
        self,
        sub_gray: np.ndarray,
        sub_edges: np.ndarray,
        bg_value: float,
        offset_x: int,
        offset_y: int,
    ) -> BoundingBox | None:
        diff = np.abs(sub_gray.astype(np.float32) - bg_value)
        mask = (diff > 10.0) | (sub_edges > 0)
        ys, xs = np.where(mask)
        if xs.size == 0 or ys.size == 0:
            return None
        x1 = int(xs.min()) + offset_x
        y1 = int(ys.min()) + offset_y
        x2 = int(xs.max()) + 1 + offset_x
        y2 = int(ys.max()) + 1 + offset_y
        w = x2 - x1
        h = y2 - y1
        if w < self._min_panel_width or h < self._min_panel_height or w * h < self._min_panel_area:
            return None
        return BoundingBox(x1=x1, y1=y1, x2=x2, y2=y2)

    def _measure_border_support(
        self,
        gray: np.ndarray,
        edges: np.ndarray,
        bg_value: float,
        bbox: BoundingBox,
    ) -> float:
        return self._measure_border_support_local(
            gray[bbox.y1 : bbox.y2, bbox.x1 : bbox.x2],
            edges[bbox.y1 : bbox.y2, bbox.x1 : bbox.x2],
            bg_value,
        )

    @staticmethod
    def _measure_border_support_local(
        crop_gray: np.ndarray,
        crop_edges: np.ndarray,
        bg_value: float,
    ) -> float:
        h, w = crop_gray.shape[:2]
        if h < 10 or w < 10:
            return 0.0
        t = min(4, max(2, min(h, w) // 40))

        def side_score(g_strip: np.ndarray, e_strip: np.ndarray, axis: int) -> float:
            diff = np.abs(g_strip.astype(np.float32) - bg_value)
            strong_bg_contrast = (diff > 35.0).any(axis=axis)
            strong_edge = (e_strip > 0).any(axis=axis)
            return float((strong_bg_contrast | strong_edge).mean())

        top = side_score(crop_gray[:t, :], crop_edges[:t, :], axis=0)
        bottom = side_score(crop_gray[-t:, :], crop_edges[-t:, :], axis=0)
        left = side_score(crop_gray[:, :t], crop_edges[:, :t], axis=1)
        right = side_score(crop_gray[:, -t:], crop_edges[:, -t:], axis=1)
        return float(
            min(top, bottom, left, right) * 0.6 + np.mean([top, bottom, left, right]) * 0.4
        )

    @staticmethod
    def _has_ambiguous_internal_divider(crop_gray: np.ndarray, bg_value: float) -> bool:
        h, w = crop_gray.shape[:2]
        if h < 220 or w < 80:
            return False
        inner = crop_gray[int(h * 0.12) : int(h * 0.88), :]
        if inner.shape[0] < 40:
            return False
        diff = np.abs(inner.astype(np.float32) - bg_value)
        bg_ratio = (diff <= 20.0).mean(axis=1)
        row_std = inner.std(axis=1)
        near_gutter = (bg_ratio >= 0.82) & (bg_ratio < 0.965) & (row_std <= 35.0)
        return int(near_gutter.sum()) >= 8

    @staticmethod
    def _consolidate_candidates(candidates: list[_CandidateBox]) -> list[_CandidateBox]:
        if len(candidates) <= 1:
            return list(candidates)
        ranked = sorted(
            candidates,
            key=lambda item: (item.has_clear_border, item.confidence, item.bbox.area),
            reverse=True,
        )
        kept: list[_CandidateBox] = []
        for cand in ranked:
            is_duplicate = False
            for existing in kept:
                if cand.bbox.iou(existing.bbox) >= 0.80:
                    is_duplicate = True
                    break
                if existing.has_clear_border and cand.bbox.containment_ratio(existing.bbox) >= 0.90:
                    is_duplicate = True
                    break
            if not is_duplicate:
                kept.append(cand)
        return kept
