from typing import Protocol

from manhwa_ocr.domain.models import TextRegion


class ReadingOrderResolver(Protocol):
    def resolve(self, regions: list[TextRegion]) -> list[TextRegion]: ...
