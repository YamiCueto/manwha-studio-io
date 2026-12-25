from __future__ import annotations

from pathlib import Path

from PIL import Image

from manhwa_ocr.domain.models import LoadedImage, Panel, PersistenceError


class PillowPanelImageExporter:
    def export(
        self,
        image: LoadedImage,
        panels: list[Panel],
        output_dir: Path,
    ) -> list[Panel]:
        panels_dir = output_dir / "panels"
        try:
            panels_dir.mkdir(parents=True, exist_ok=True)
            canvas = Image.frombytes("RGB", (image.width, image.height), image.pixels)
            updated: list[Panel] = []
            for panel in panels:
                bbox = panel.bbox.clamp(image.width, image.height)
                crop = canvas.crop((bbox.x1, bbox.y1, bbox.x2, bbox.y2))
                target = panels_dir / f"{panel.id}.png"
                tmp_path = target.with_suffix(".png.tmp")
                crop.save(tmp_path, format="PNG")
                tmp_path.replace(target)
                rel_path = target.relative_to(output_dir).as_posix()
                updated.append(panel.model_copy(update={"crop_path": rel_path}))
            return updated
        except OSError as exc:
            raise PersistenceError(
                f"Failed to export panel crops to '{panels_dir}': {exc}"
            ) from exc
