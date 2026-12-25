from pathlib import Path
from typing import Protocol

from manhwa_ocr.domain.models import LoadedImage, OcrResult


class ImageAnnotator(Protocol):
    def render(self, image: LoadedImage, result: OcrResult, output_path: Path) -> Path: ...
