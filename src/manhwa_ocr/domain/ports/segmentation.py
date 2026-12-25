from pathlib import Path
from typing import Protocol

from manhwa_ocr.domain.models.ocr import LoadedImage, TextRegion
from manhwa_ocr.domain.models.segmentation import (
    DialogueCandidate,
    Panel,
    PanelDetectionResult,
    PanelTextAssociation,
    ReadingDirection,
    SegmentationResult,
)


class PanelDetector(Protocol):
    def detect(self, image: LoadedImage) -> PanelDetectionResult: ...


class PanelReadingOrderResolver(Protocol):
    def resolve(self, panels: list[Panel], direction: ReadingDirection) -> list[Panel]: ...


class DialogueCandidateDetector(Protocol):
    def detect(self, image: LoadedImage, panels: list[Panel]) -> list[DialogueCandidate]: ...


class TextRegionAssociator(Protocol):
    def associate(
        self,
        panels: list[Panel],
        regions: list[TextRegion],
        dialogue_candidates: list[DialogueCandidate],
        direction: ReadingDirection,
    ) -> list[PanelTextAssociation]: ...


class PanelImageExporter(Protocol):
    def export(
        self,
        image: LoadedImage,
        panels: list[Panel],
        output_dir: Path,
    ) -> list[Panel]: ...


class SegmentationResultRepository(Protocol):
    def save(self, result: SegmentationResult, output_path: Path) -> Path: ...


class SegmentationAnnotator(Protocol):
    def render(
        self,
        image: LoadedImage,
        result: SegmentationResult,
        output_path: Path,
    ) -> Path: ...
