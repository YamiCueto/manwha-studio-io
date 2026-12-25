from manhwa_ocr.infrastructure.ocr.paddle_engine import (
    DEFAULT_OCR_VERSION,
    PaddleOcrEngine,
    compute_vertical_tiles,
    deduplicate_detections,
)

__all__ = [
    "DEFAULT_OCR_VERSION",
    "PaddleOcrEngine",
    "compute_vertical_tiles",
    "deduplicate_detections",
]
