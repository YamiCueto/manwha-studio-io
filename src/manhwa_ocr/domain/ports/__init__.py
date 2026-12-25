from manhwa_ocr.domain.ports.annotator import ImageAnnotator
from manhwa_ocr.domain.ports.batch import (
    BatchJobRepository,
    ChapterPageRepository,
    ZipArchiveExtractor,
)
from manhwa_ocr.domain.ports.image_preprocessor import ImagePreprocessor
from manhwa_ocr.domain.ports.image_reader import ImageReader
from manhwa_ocr.domain.ports.ocr_engine import OcrEngine
from manhwa_ocr.domain.ports.persistence import (
    ArtifactRepository,
    ChapterRepository,
    ProcessingRunRepository,
    ProjectRepository,
    SourceImageRepository,
    UnitOfWork,
)
from manhwa_ocr.domain.ports.reading_order import ReadingOrderResolver
from manhwa_ocr.domain.ports.repository import OcrResultRepository
from manhwa_ocr.domain.ports.review import PageReviewRepository
from manhwa_ocr.domain.ports.segmentation import (
    DialogueCandidateDetector,
    PanelDetector,
    PanelImageExporter,
    PanelReadingOrderResolver,
    SegmentationAnnotator,
    SegmentationResultRepository,
    TextRegionAssociator,
)

__all__ = [
    "ArtifactRepository",
    "BatchJobRepository",
    "ChapterPageRepository",
    "ChapterRepository",
    "DialogueCandidateDetector",
    "ImageAnnotator",
    "ImagePreprocessor",
    "ImageReader",
    "OcrEngine",
    "OcrResultRepository",
    "PageReviewRepository",
    "PanelDetector",
    "PanelImageExporter",
    "PanelReadingOrderResolver",
    "ProcessingRunRepository",
    "ProjectRepository",
    "ReadingOrderResolver",
    "SegmentationAnnotator",
    "SegmentationResultRepository",
    "SourceImageRepository",
    "TextRegionAssociator",
    "UnitOfWork",
    "ZipArchiveExtractor",
]
