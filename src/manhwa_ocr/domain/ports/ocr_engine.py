from typing import Protocol

from manhwa_ocr.domain.models import (
    EngineMetadata,
    PreparedImage,
    RawTextDetection,
    SupportedLanguage,
)


class OcrEngine(Protocol):
    def metadata(self, language: SupportedLanguage, device: str) -> EngineMetadata: ...

    def recognize(
        self,
        image: PreparedImage,
        language: SupportedLanguage,
        device: str,
    ) -> list[RawTextDetection]: ...
