from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

from manhwa_ocr.domain.models import (
    EngineMetadata,
    OcrInferenceError,
    PreparedImage,
    RawTextDetection,
    SupportedLanguage,
    UnsupportedLanguageError,
)

DEFAULT_OCR_VERSION = "PP-OCRv5"
DEFAULT_TILE_HEIGHT = 1400
DEFAULT_TILE_OVERLAP = 180
REQUIRED_MODEL_FILES: tuple[str, ...] = ("inference.json", "inference.pdiparams", "inference.yml")

_SUPPORTED_LANG_VALUES: frozenset[str] = frozenset(lang.value for lang in SupportedLanguage)
_PP_OCRV5_MODELS: dict[SupportedLanguage, tuple[str, str]] = {
    SupportedLanguage.SPANISH: ("PP-OCRv5_server_det", "latin_PP-OCRv5_mobile_rec"),
    SupportedLanguage.ENGLISH: ("PP-OCRv5_server_det", "en_PP-OCRv5_mobile_rec"),
    SupportedLanguage.KOREAN: ("PP-OCRv5_server_det", "korean_PP-OCRv5_mobile_rec"),
    SupportedLanguage.JAPAN: ("PP-OCRv5_server_det", "PP-OCRv5_server_rec"),
}


def resolve_model_cache_dir(cache_dir: Path | None = None) -> Path:
    if cache_dir is not None:
        return cache_dir
    env_cache = os.environ.get("PADDLE_PDX_CACHE_HOME")
    if env_cache:
        return Path(env_cache)
    return Path.home() / ".paddlex"


def resolve_expected_model_names(
    language: SupportedLanguage, ocr_version: str = DEFAULT_OCR_VERSION
) -> tuple[str, str] | None:
    if ocr_version == "PP-OCRv5":
        return _PP_OCRV5_MODELS.get(language)
    return None


def find_missing_local_models(
    model_names: tuple[str, ...], cache_dir: Path
) -> tuple[list[str], dict[str, Path]]:
    models_root = cache_dir / "official_models"
    missing: list[str] = []
    resolved: dict[str, Path] = {}
    for model_name in model_names:
        model_dir = models_root / model_name
        if not model_dir.is_dir():
            missing.append(model_name)
            continue
        missing_files = [
            filename for filename in REQUIRED_MODEL_FILES if not (model_dir / filename).is_file()
        ]
        if missing_files:
            missing.append(f"{model_name} (incomplete: missing {', '.join(missing_files)})")
            continue
        resolved[model_name] = model_dir
    return missing, resolved


@dataclass(frozen=True)
class _TileSlice:
    y_start: int
    y_end: int


def compute_vertical_tiles(
    height: int,
    tile_height: int = DEFAULT_TILE_HEIGHT,
    overlap: int = DEFAULT_TILE_OVERLAP,
) -> list[_TileSlice]:
    if height <= 0:
        raise ValueError("Image height must be positive.")
    if tile_height <= 0:
        raise ValueError("tile_height must be positive.")
    if overlap < 0 or overlap >= tile_height:
        raise ValueError("overlap must satisfy 0 <= overlap < tile_height.")
    if height <= tile_height:
        return [_TileSlice(y_start=0, y_end=height)]

    tiles: list[_TileSlice] = []
    step = tile_height - overlap
    y_start = 0
    while y_start < height:
        y_end = min(y_start + tile_height, height)
        tiles.append(_TileSlice(y_start=y_start, y_end=y_end))
        if y_end >= height:
            break
        y_start += step
    return tiles


def _bbox_from_polygon(
    polygon: list[tuple[float, float]], offset_y: float
) -> tuple[float, float, float, float]:
    xs = [point[0] for point in polygon]
    ys = [point[1] + offset_y for point in polygon]
    return min(xs), min(ys), max(xs), max(ys)


def _iou(
    box_a: tuple[float, float, float, float], box_b: tuple[float, float, float, float]
) -> float:
    ix1 = max(box_a[0], box_b[0])
    iy1 = max(box_a[1], box_b[1])
    ix2 = min(box_a[2], box_b[2])
    iy2 = min(box_a[3], box_b[3])
    iw = max(0.0, ix2 - ix1)
    ih = max(0.0, iy2 - iy1)
    inter = iw * ih
    if inter <= 0.0:
        return 0.0
    area_a = max(0.0, box_a[2] - box_a[0]) * max(0.0, box_a[3] - box_a[1])
    area_b = max(0.0, box_b[2] - box_b[0]) * max(0.0, box_b[3] - box_b[1])
    union = area_a + area_b - inter
    return inter / union if union > 0.0 else 0.0


def deduplicate_detections(
    detections: list[RawTextDetection],
    iou_threshold: float = 0.5,
) -> list[RawTextDetection]:
    if len(detections) <= 1:
        return list(detections)

    ranked = sorted(detections, key=lambda item: item.confidence, reverse=True)
    kept: list[RawTextDetection] = []
    kept_boxes: list[tuple[float, float, float, float]] = []

    for candidate in ranked:
        cand_box = _bbox_from_polygon(candidate.polygon, candidate.offset_y)
        is_duplicate = False
        for existing_box in kept_boxes:
            if _iou(cand_box, existing_box) >= iou_threshold:
                is_duplicate = True
                break
        if not is_duplicate:
            kept.append(candidate)
            kept_boxes.append(cand_box)
    return kept


class PaddleOcrEngine:
    def __init__(
        self,
        *,
        ocr_version: str = DEFAULT_OCR_VERSION,
        offline: bool = False,
        disable_mkldnn: bool = True,
        tile_height: int = DEFAULT_TILE_HEIGHT,
        tile_overlap: int = DEFAULT_TILE_OVERLAP,
        model_cache_dir: Path | None = None,
    ) -> None:
        self._ocr_version = ocr_version
        self._offline = offline
        self._disable_mkldnn = disable_mkldnn
        self._tile_height = tile_height
        self._tile_overlap = tile_overlap
        self._model_cache_dir = model_cache_dir
        self._pipelines: dict[tuple[str, str], Any] = {}

    def metadata(self, language: SupportedLanguage, device: str) -> EngineMetadata:
        return EngineMetadata(
            name="PaddleOCR",
            model=self._ocr_version,
            device=device,
            language=language,
        )

    def _validate_request(self, language: SupportedLanguage, device: str) -> None:
        if language.value not in _SUPPORTED_LANG_VALUES:
            raise UnsupportedLanguageError(f"Unsupported OCR language: {language}")
        if device != "cpu":
            raise OcrInferenceError(f"Unsupported device '{device}'. Only 'cpu' is enabled.")

    def _get_pipeline(self, language: SupportedLanguage, device: str) -> Any:
        key = (language.value, device)
        if key in self._pipelines:
            return self._pipelines[key]

        local_model_dirs: dict[str, Path] = {}
        expected_models = resolve_expected_model_names(language, self._ocr_version)
        if self._offline:
            if expected_models is None:
                raise OcrInferenceError(
                    f"Offline mode cannot verify local models for "
                    f"ocr_version={self._ocr_version} and lang={language.value}."
                )
            cache_dir = resolve_model_cache_dir(self._model_cache_dir)
            missing, local_model_dirs = find_missing_local_models(expected_models, cache_dir)
            if missing:
                missing_list = ", ".join(missing)
                raise OcrInferenceError(
                    f"Offline mode failed: missing local model(s) [{missing_list}] "
                    f"under '{cache_dir / 'official_models'}'. "
                    "No remote download was attempted."
                )
            os.environ["PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK"] = "True"
        if self._disable_mkldnn:
            os.environ["FLAGS_use_mkldnn"] = "0"  # noqa: SIM112
            os.environ["PADDLE_PDX_ENABLE_MKLDNN_BYDEFAULT"] = "0"

        try:
            from paddleocr import PaddleOCR

            init_kwargs: dict[str, Any] = {
                "device": device,
                "use_doc_orientation_classify": False,
                "use_doc_unwarping": False,
                "use_textline_orientation": False,
            }
            if self._offline and expected_models is not None:
                det_name, rec_name = expected_models
                init_kwargs["text_detection_model_name"] = det_name
                init_kwargs["text_detection_model_dir"] = str(local_model_dirs[det_name])
                init_kwargs["text_recognition_model_name"] = rec_name
                init_kwargs["text_recognition_model_dir"] = str(local_model_dirs[rec_name])
            else:
                init_kwargs["lang"] = language.value
                init_kwargs["ocr_version"] = self._ocr_version
            if self._disable_mkldnn:
                init_kwargs["enable_mkldnn"] = False

            pipeline = PaddleOCR(**init_kwargs)
        except Exception as exc:
            raise OcrInferenceError(
                f"Failed to initialize PaddleOCR ({self._ocr_version}, "
                f"lang={language.value}): {exc}"
            ) from exc

        self._pipelines[key] = pipeline
        return pipeline

    @staticmethod
    def _extract_detections(raw_results: Any, offset_y: float) -> list[RawTextDetection]:
        detections: list[RawTextDetection] = []
        if not raw_results:
            return detections

        for item in raw_results:
            payload = getattr(item, "json", None)
            if isinstance(payload, dict) and "res" in payload:
                res = payload["res"]
            elif isinstance(item, dict) and "res" in item:
                res = item["res"]
            elif isinstance(item, dict):
                res = item
            else:
                res = item

            texts = res.get("rec_texts", []) if isinstance(res, dict) else res["rec_texts"]
            scores = res.get("rec_scores", []) if isinstance(res, dict) else res["rec_scores"]
            polys = res.get("rec_polys", None) if isinstance(res, dict) else None
            if polys is None:
                polys = res.get("dt_polys", []) if isinstance(res, dict) else res["dt_polys"]

            for text, score, poly in zip(texts, scores, polys, strict=False):
                points = [(float(pt[0]), float(pt[1])) for pt in poly]
                if len(points) < 3:
                    continue
                detections.append(
                    RawTextDetection(
                        text=str(text),
                        confidence=float(score),
                        polygon=points,
                        offset_x=0.0,
                        offset_y=offset_y,
                    )
                )
        return detections

    def recognize(
        self,
        image: PreparedImage,
        language: SupportedLanguage,
        device: str,
    ) -> list[RawTextDetection]:
        self._validate_request(language, device)
        pipeline = self._get_pipeline(language, device)

        rgb = np.frombuffer(image.pixels, dtype=np.uint8).reshape(
            (image.height, image.width, image.channels)
        )
        bgr = np.ascontiguousarray(rgb[:, :, ::-1])

        tiles = compute_vertical_tiles(
            height=image.height,
            tile_height=self._tile_height,
            overlap=self._tile_overlap,
        )

        collected: list[RawTextDetection] = []
        try:
            for tile in tiles:
                crop = np.ascontiguousarray(bgr[tile.y_start : tile.y_end, :, :])
                raw_results = pipeline.predict(crop)
                collected.extend(
                    self._extract_detections(raw_results, offset_y=float(tile.y_start))
                )
        except OcrInferenceError:
            raise
        except Exception as exc:
            raise OcrInferenceError(
                f"PaddleOCR inference failed for lang={language.value}: {exc}"
            ) from exc

        return deduplicate_detections(collected)
