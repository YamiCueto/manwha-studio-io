from manhwa_ocr.infrastructure.ocr.paddle_engine import (
    DEFAULT_OCR_VERSION,
    REQUIRED_MODEL_FILES,
    PaddleOcrEngine,
    compute_vertical_tiles,
    deduplicate_detections,
    find_missing_local_models,
    resolve_expected_model_names,
    resolve_model_cache_dir,
)

__all__ = [
    "DEFAULT_OCR_VERSION",
    "PaddleOcrEngine",
    "REQUIRED_MODEL_FILES",
    "compute_vertical_tiles",
    "deduplicate_detections",
    "find_missing_local_models",
    "resolve_expected_model_names",
    "resolve_model_cache_dir",
]
