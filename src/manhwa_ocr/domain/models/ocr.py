from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, field_validator


class SupportedLanguage(StrEnum):
    KOREAN = "korean"
    JAPAN = "japan"
    ENGLISH = "en"
    SPANISH = "es"


SUPPORTED_IMAGE_FORMATS: frozenset[str] = frozenset({"PNG", "JPEG", "WEBP"})
SCHEMA_VERSION = "1.0.0"

Point = tuple[int, int]
Polygon = list[Point]


def normalize_polygon(
    polygon: list[tuple[float, float]] | list[list[float]],
    scale_x: float,
    scale_y: float,
    max_width: int,
    max_height: int,
    offset_x: float = 0.0,
    offset_y: float = 0.0,
) -> Polygon:
    if scale_x <= 0 or scale_y <= 0:
        raise ValueError("Scale factors must be positive.")
    if max_width <= 0 or max_height <= 0:
        raise ValueError("Image dimensions must be positive.")
    normalized: Polygon = []
    for raw_x, raw_y in polygon:
        x = round((float(raw_x) + offset_x) / scale_x)
        y = round((float(raw_y) + offset_y) / scale_y)
        clamped_x = min(max(x, 0), max_width - 1)
        clamped_y = min(max(y, 0), max_height - 1)
        normalized.append((clamped_x, clamped_y))
    return normalized


class SourceMetadata(BaseModel):
    model_config = ConfigDict(frozen=True)

    filename: str = Field(min_length=1)
    width: int = Field(gt=0)
    height: int = Field(gt=0)


class EngineMetadata(BaseModel):
    model_config = ConfigDict(frozen=True)

    name: str = Field(min_length=1)
    model: str = Field(min_length=1)
    device: str = Field(min_length=1)
    language: SupportedLanguage


class TextRegion(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: str = Field(pattern=r"^region_\d{3,}$")
    text: str
    confidence: float = Field(ge=0.0, le=1.0)
    polygon: list[list[int]] = Field(min_length=3)
    reading_order: int = Field(ge=1)
    type: str = Field(default="unclassified", min_length=1)
    speaker_id: str | None = None
    requires_review: bool

    @field_validator("polygon")
    @classmethod
    def validate_polygon_points(cls, value: list[list[int]]) -> list[list[int]]:
        for point in value:
            if len(point) != 2:
                raise ValueError("Each polygon point must contain exactly [x, y].")
            if point[0] < 0 or point[1] < 0:
                raise ValueError("Polygon coordinates must be non-negative.")
        return value


class ProcessingMetrics(BaseModel):
    model_config = ConfigDict(frozen=True)

    processing_time_ms: int = Field(ge=0)
    regions_detected: int = Field(ge=0)


class OcrResult(BaseModel):
    model_config = ConfigDict(frozen=True)

    schema_version: str = SCHEMA_VERSION
    source: SourceMetadata
    engine: EngineMetadata
    regions: list[TextRegion]
    metrics: ProcessingMetrics


@dataclass(frozen=True)
class CoordinateTransform:
    scale_x: float = 1.0
    scale_y: float = 1.0
    offset_x: float = 0.0
    offset_y: float = 0.0

    def __post_init__(self) -> None:
        if self.scale_x <= 0 or self.scale_y <= 0:
            raise ValueError("Scale factors must be positive.")


@dataclass(frozen=True)
class LoadedImage:
    source_path: Path
    filename: str
    image_format: str
    width: int
    height: int
    pixels: bytes
    channels: int = 3

    def __post_init__(self) -> None:
        if self.width <= 0 or self.height <= 0:
            raise ValueError("Image dimensions must be positive.")
        if self.channels != 3:
            raise ValueError("Loaded images must be normalized to 3 RGB channels.")
        expected = self.width * self.height * self.channels
        if len(self.pixels) != expected:
            raise ValueError(f"Expected {expected} pixel bytes, got {len(self.pixels)}.")


@dataclass(frozen=True)
class PreparedImage:
    width: int
    height: int
    pixels: bytes
    channels: int
    transform: CoordinateTransform
    original_width: int
    original_height: int


@dataclass(frozen=True)
class RawTextDetection:
    text: str
    confidence: float
    polygon: list[tuple[float, float]]
    offset_x: float = 0.0
    offset_y: float = 0.0


@dataclass(frozen=True)
class ExtractionRequest:
    input_path: Path
    output_dir: Path
    language: SupportedLanguage
    min_confidence: float = 0.80
    device: str = "cpu"
    run_id: str | None = None

    def __post_init__(self) -> None:
        if not 0.0 <= self.min_confidence <= 1.0:
            raise ValueError("min_confidence must be between 0.0 and 1.0.")
        if self.device != "cpu":
            raise ValueError("Only 'cpu' device is supported in Sprint 0.")
