from pathlib import Path
from typing import Protocol

from manhwa_ocr.domain.models import LoadedImage


class ImageReader(Protocol):
    def read(self, path: Path) -> LoadedImage: ...
