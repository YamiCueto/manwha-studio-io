from typing import Protocol

from manhwa_ocr.domain.models import LoadedImage, PreparedImage


class ImagePreprocessor(Protocol):
    def prepare(self, image: LoadedImage) -> PreparedImage: ...
