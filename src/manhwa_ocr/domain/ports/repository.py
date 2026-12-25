from pathlib import Path
from typing import Protocol

from manhwa_ocr.domain.models import OcrResult


class OcrResultRepository(Protocol):
    def save(self, result: OcrResult, output_path: Path) -> Path: ...
