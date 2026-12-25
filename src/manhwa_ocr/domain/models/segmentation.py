from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, model_validator

from manhwa_ocr.domain.models.ocr import EngineMetadata, SourceMetadata, SupportedLanguage

SEGMENTATION_SCHEMA_VERSION = "1.0.0"


class ReadingDirection(StrEnum):
    LTR = "ltr"
    RTL = "rtl"


class DialogueCandidateKind(StrEnum):
    OVAL_BALLOON = "oval_balloon"
    RECTANGULAR_BALLOON = "rectangular_balloon"
    NARRATION_BOX = "narration_box"
    TEXT_WITHOUT_BALLOON = "text_without_balloon"


class AssociationStatus(StrEnum):
    ASSIGNED = "assigned"
    UNASSIGNED = "unassigned"
    AMBIGUOUS = "ambiguous"


class BoundingBox(BaseModel):
    model_config = ConfigDict(frozen=True)

    x1: int = Field(ge=0)
    y1: int = Field(ge=0)
    x2: int = Field(gt=0)
    y2: int = Field(gt=0)

    @model_validator(mode="after")
    def validate_order(self) -> BoundingBox:
        if self.x2 <= self.x1:
            raise ValueError("BoundingBox requires x2 > x1.")
        if self.y2 <= self.y1:
            raise ValueError("BoundingBox requires y2 > y1.")
        return self

    @property
    def width(self) -> int:
        return self.x2 - self.x1

    @property
    def height(self) -> int:
        return self.y2 - self.y1

    @property
    def area(self) -> int:
        return self.width * self.height

    @property
    def center_x(self) -> float:
        return (self.x1 + self.x2) / 2.0

    @property
    def center_y(self) -> float:
        return (self.y1 + self.y2) / 2.0

    def intersection_area(self, other: BoundingBox) -> int:
        ix1 = max(self.x1, other.x1)
        iy1 = max(self.y1, other.y1)
        ix2 = min(self.x2, other.x2)
        iy2 = min(self.y2, other.y2)
        if ix2 <= ix1 or iy2 <= iy1:
            return 0
        return (ix2 - ix1) * (iy2 - iy1)

    def iou(self, other: BoundingBox) -> float:
        inter = self.intersection_area(other)
        if inter == 0:
            return 0.0
        union = self.area + other.area - inter
        return inter / float(union) if union > 0 else 0.0

    def containment_ratio(self, container: BoundingBox) -> float:
        inter = self.intersection_area(container)
        return inter / float(self.area) if self.area > 0 else 0.0

    def clamp(self, max_width: int, max_height: int) -> BoundingBox:
        if max_width <= 0 or max_height <= 0:
            raise ValueError("Clamp bounds must be positive.")
        cx1 = min(max(self.x1, 0), max_width - 1)
        cy1 = min(max(self.y1, 0), max_height - 1)
        cx2 = min(max(self.x2, cx1 + 1), max_width)
        cy2 = min(max(self.y2, cy1 + 1), max_height)
        return BoundingBox(x1=cx1, y1=cy1, x2=cx2, y2=cy2)

    def translate(self, dx: int, dy: int) -> BoundingBox:
        return BoundingBox(x1=self.x1 + dx, y1=self.y1 + dy, x2=self.x2 + dx, y2=self.y2 + dy)

    @classmethod
    def from_polygon(
        cls,
        polygon: list[list[int]],
        max_width: int,
        max_height: int,
    ) -> BoundingBox:
        if not polygon:
            raise ValueError("Polygon cannot be empty.")
        xs = [int(point[0]) for point in polygon]
        ys = [int(point[1]) for point in polygon]
        raw = cls(x1=max(min(xs), 0), y1=max(min(ys), 0), x2=max(xs) + 1, y2=max(ys) + 1)
        return raw.clamp(max_width, max_height)


class Panel(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: str = Field(pattern=r"^panel_\d{3,}$")
    bbox: BoundingBox
    reading_order: int = Field(ge=1)
    confidence: float = Field(ge=0.0, le=1.0)
    detection_method: str = Field(min_length=1)
    has_clear_border: bool
    requires_review: bool
    crop_path: str | None = None


class PanelDetectionResult(BaseModel):
    model_config = ConfigDict(frozen=True)

    panels: list[Panel]
    image_width: int = Field(gt=0)
    image_height: int = Field(gt=0)
    is_ambiguous: bool = False
    warnings: list[str] = Field(default_factory=list)


class DialogueCandidate(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: str = Field(pattern=r"^dialogue_\d{3,}$")
    bbox: BoundingBox
    kind: DialogueCandidateKind
    confidence: float = Field(ge=0.0, le=1.0)
    panel_id: str | None = None
    local_bbox: BoundingBox | None = None
    requires_review: bool = True
    detection_method: str = Field(min_length=1)


class PanelTextAssociation(BaseModel):
    model_config = ConfigDict(frozen=True)

    region_id: str = Field(pattern=r"^region_\d{3,}$")
    text: str
    confidence: float = Field(ge=0.0, le=1.0)
    global_bbox: BoundingBox
    polygon: list[list[int]] = Field(min_length=3)
    panel_id: str | None = None
    local_bbox: BoundingBox | None = None
    local_polygon: list[list[int]] | None = None
    dialogue_candidate_id: str | None = None
    status: AssociationStatus
    reading_order: int = Field(ge=1)
    overlap_ratio: float = Field(ge=0.0, le=1.0)
    requires_review: bool
    candidate_panel_ids: list[str] = Field(default_factory=list)


@dataclass(frozen=True)
class SegmentationRequest:
    input_path: Path
    output_dir: Path
    reading_order: ReadingDirection = ReadingDirection.LTR
    detect_dialogue: bool = False
    run_ocr: bool = False
    language: SupportedLanguage | None = None
    offline: bool = False
    min_confidence: float = 0.80
    run_id: str | None = None

    def __post_init__(self) -> None:
        if not 0.0 <= self.min_confidence <= 1.0:
            raise ValueError("min_confidence must be between 0.0 and 1.0.")
        if self.run_ocr and self.language is None:
            raise ValueError("language is required when run_ocr is enabled.")
        if not self.run_ocr and self.language is not None:
            raise ValueError("language cannot be specified when run_ocr is disabled.")


class SegmentationMetrics(BaseModel):
    model_config = ConfigDict(frozen=True)

    processing_time_ms: int = Field(ge=0)
    peak_memory_mb: float = Field(ge=0.0)
    peak_python_tracked_mb: float | None = Field(default=None, ge=0.0)
    peak_rss_mb: float | None = Field(default=None, ge=0.0)
    rss_sampling_method: str | None = None
    panels_detected: int = Field(ge=0)
    panels_requiring_review: int = Field(ge=0)
    dialogue_candidates_detected: int = Field(ge=0)
    text_regions_detected: int = Field(ge=0)
    text_regions_assigned: int = Field(ge=0)
    text_regions_unassigned: int = Field(ge=0)
    text_regions_ambiguous: int = Field(ge=0)
    ocr_executed: bool = False
    ocr_processing_time_ms: int = Field(default=0, ge=0)


class SegmentationResult(BaseModel):
    model_config = ConfigDict(frozen=True)

    schema_version: str = SEGMENTATION_SCHEMA_VERSION
    source: SourceMetadata
    reading_order: ReadingDirection
    engine: EngineMetadata | None = None
    panels: list[Panel]
    dialogue_candidates: list[DialogueCandidate]
    text_associations: list[PanelTextAssociation]
    warnings: list[str] = Field(default_factory=list)
    metrics: SegmentationMetrics
    artifacts: dict[str, str] = Field(default_factory=dict)
