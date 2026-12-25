from __future__ import annotations

import json
from pathlib import Path

from manhwa_ocr.domain.models import PersistenceError, SegmentationResult


class JsonSegmentationResultRepository:
    def save(self, result: SegmentationResult, output_path: Path) -> Path:
        try:
            output_path.parent.mkdir(parents=True, exist_ok=True)
            payload = json.dumps(
                result.model_dump(mode="json"),
                ensure_ascii=False,
                indent=2,
            )
            tmp_path = output_path.with_suffix(f"{output_path.suffix}.tmp")
            tmp_path.write_text(payload + "\n", encoding="utf-8")
            tmp_path.replace(output_path)
            return output_path
        except OSError as exc:
            raise PersistenceError(
                f"Failed to write segmentation JSON result '{output_path}': {exc}"
            ) from exc
