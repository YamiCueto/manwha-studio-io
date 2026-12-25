from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from manhwa_ocr.domain.models import (
    AssociationStatus,
    DialogueCandidateKind,
    LoadedImage,
    PersistenceError,
    SegmentationResult,
)

_PANEL_CLEAR_COLOR = (16, 185, 129)
_PANEL_REVIEW_COLOR = (245, 158, 11)
_DIALOGUE_COLOR = (59, 130, 246)
_NARRATION_COLOR = (139, 92, 246)
_TEXT_ASSIGNED_COLOR = (14, 165, 233)
_TEXT_WARN_COLOR = (239, 68, 68)
_LABEL_TEXT_COLOR = (255, 255, 255)


class PillowSegmentationAnnotator:
    def __init__(self, line_width: int = 3) -> None:
        self._line_width = max(line_width, 1)

    def render(
        self,
        image: LoadedImage,
        result: SegmentationResult,
        output_path: Path,
    ) -> Path:
        try:
            output_path.parent.mkdir(parents=True, exist_ok=True)
            canvas = Image.frombytes("RGB", (image.width, image.height), image.pixels)
            draw = ImageDraw.Draw(canvas)
            font = ImageFont.load_default()

            for panel in result.panels:
                color = _PANEL_REVIEW_COLOR if panel.requires_review else _PANEL_CLEAR_COLOR
                b = panel.bbox
                draw.rectangle(
                    [b.x1, b.y1, b.x2 - 1, b.y2 - 1], outline=color, width=self._line_width
                )
                suffix = " ?" if panel.requires_review else ""
                label = f"#{panel.reading_order} {panel.id} ({panel.confidence:.2f}){suffix}"
                self._draw_badge(draw, font, label, b.x1, b.y1, image.width, color)

            for cand in result.dialogue_candidates:
                color = (
                    _NARRATION_COLOR
                    if cand.kind == DialogueCandidateKind.NARRATION_BOX
                    else _DIALOGUE_COLOR
                )
                b = cand.bbox
                draw.rectangle([b.x1, b.y1, b.x2 - 1, b.y2 - 1], outline=color, width=2)
                self._draw_badge(
                    draw,
                    font,
                    f"{cand.id}:{cand.kind.value}",
                    b.x1,
                    b.y1,
                    image.width,
                    color,
                )

            for assoc in result.text_associations:
                color = (
                    _TEXT_ASSIGNED_COLOR
                    if assoc.status == AssociationStatus.ASSIGNED and not assoc.requires_review
                    else _TEXT_WARN_COLOR
                )
                points = [(int(p[0]), int(p[1])) for p in assoc.polygon]
                draw.polygon(points, outline=color, width=2)
                owner = assoc.panel_id or "unassigned"
                label = f"T#{assoc.reading_order}->{owner}"
                self._draw_badge(
                    draw,
                    font,
                    label,
                    assoc.global_bbox.x1,
                    assoc.global_bbox.y2 + 2,
                    image.width,
                    color,
                    prefer_below=True,
                )

            tmp_path = output_path.with_suffix(f"{output_path.suffix}.tmp")
            canvas.save(tmp_path, format="PNG")
            tmp_path.replace(output_path)
            return output_path
        except OSError as exc:
            raise PersistenceError(
                f"Failed to write segmentation diagnostic image '{output_path}': {exc}"
            ) from exc

    @staticmethod
    def _draw_badge(
        draw: ImageDraw.ImageDraw,
        font: ImageFont.ImageFont,
        label: str,
        anchor_x: int,
        anchor_y: int,
        image_width: int,
        color: tuple[int, int, int],
        prefer_below: bool = False,
    ) -> None:
        bbox = draw.textbbox((0, 0), label, font=font)
        text_w = bbox[2] - bbox[0]
        text_h = bbox[3] - bbox[1]
        pad = 3
        box_w = text_w + pad * 2
        box_h = text_h + pad * 2
        label_x = min(max(anchor_x, 0), max(image_width - box_w, 0))
        if prefer_below:
            label_y = max(anchor_y, 0)
        else:
            label_y = anchor_y - box_h - 2 if anchor_y - box_h - 2 >= 0 else anchor_y + 2
        draw.rectangle([label_x, label_y, label_x + box_w, label_y + box_h], fill=color)
        draw.text((label_x + pad, label_y + pad), label, fill=_LABEL_TEXT_COLOR, font=font)
