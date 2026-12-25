from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from manhwa_ocr.domain.models import LoadedImage, OcrResult, PersistenceError

_NORMAL_COLOR = (16, 185, 129)
_REVIEW_COLOR = (239, 68, 68)
_TEXT_COLOR = (255, 255, 255)


class PillowImageAnnotator:
    def __init__(self, line_width: int = 3) -> None:
        self._line_width = max(line_width, 1)

    def render(self, image: LoadedImage, result: OcrResult, output_path: Path) -> Path:
        try:
            output_path.parent.mkdir(parents=True, exist_ok=True)
            canvas = Image.frombytes("RGB", (image.width, image.height), image.pixels)
            draw = ImageDraw.Draw(canvas)
            font = ImageFont.load_default()

            for region in result.regions:
                color = _REVIEW_COLOR if region.requires_review else _NORMAL_COLOR
                points = [(int(p[0]), int(p[1])) for p in region.polygon]
                draw.polygon(points, outline=color, width=self._line_width)

                min_x = min(p[0] for p in points)
                min_y = min(p[1] for p in points)
                suffix = " !" if region.requires_review else ""
                label = f"#{region.reading_order} {region.id} ({region.confidence:.2f}){suffix}"
                bbox = draw.textbbox((0, 0), label, font=font)
                text_w = bbox[2] - bbox[0]
                text_h = bbox[3] - bbox[1]
                pad = 4
                box_h = text_h + pad * 2
                box_w = text_w + pad * 2
                label_y = min_y - box_h - 2 if min_y - box_h - 2 >= 0 else min_y + 2
                label_x = min(max(min_x, 0), max(image.width - box_w, 0))
                draw.rectangle(
                    [label_x, label_y, label_x + box_w, label_y + box_h],
                    fill=color,
                )
                draw.text((label_x + pad, label_y + pad), label, fill=_TEXT_COLOR, font=font)

            tmp_path = output_path.with_suffix(f"{output_path.suffix}.tmp")
            canvas.save(tmp_path, format="PNG")
            tmp_path.replace(output_path)
            return output_path
        except OSError as exc:
            raise PersistenceError(
                f"Failed to write annotated image '{output_path}': {exc}"
            ) from exc
