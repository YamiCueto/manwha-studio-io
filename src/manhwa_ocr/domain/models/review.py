from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from manhwa_ocr.domain.models.errors import ManhwaOcrError
from manhwa_ocr.domain.models.persistence import utc_now


class ConcurrencyConflictError(ManhwaOcrError):
    pass


class TextClassification(StrEnum):
    DIALOGUE = "dialogue"
    NARRATION = "narration"
    SFX = "sfx"
    UNCLASSIFIED = "unclassified"


class ReviewedBBox(BaseModel):
    model_config = ConfigDict(frozen=True)

    x1: int = Field(ge=0)
    y1: int = Field(ge=0)
    x2: int = Field(gt=0)
    y2: int = Field(gt=0)

    @model_validator(mode="after")
    def validate_order(self) -> ReviewedBBox:
        if self.x2 <= self.x1 or self.y2 <= self.y1:
            raise ValueError("Bounding box requires x2 > x1 and y2 > y1.")
        return self


class ReviewedPanel(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: str = Field(min_length=1, max_length=64)
    source_panel_id: str | None = Field(default=None, max_length=64)
    reading_order: int = Field(ge=1)
    bbox: ReviewedBBox
    confidence: float = Field(default=1.0, ge=0.0, le=1.0)
    requires_review: bool = False
    is_manual: bool = False
    deleted: bool = False


class ReviewedRegion(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: str = Field(min_length=1, max_length=64)
    source_region_id: str | None = Field(default=None, max_length=64)
    panel_id: str | None = Field(default=None, max_length=64)
    dialogue_candidate_id: str | None = Field(default=None, max_length=64)
    reading_order: int = Field(ge=1)
    original_text: str = ""
    corrected_text: str = ""
    classification: TextClassification = TextClassification.UNCLASSIFIED
    bbox: ReviewedBBox
    polygon: list[list[int]] = Field(default_factory=list)
    confidence: float = Field(default=1.0, ge=0.0, le=1.0)
    requires_review: bool = False
    is_manual: bool = False
    deleted: bool = False


class PageReview(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: UUID
    project_id: UUID
    chapter_id: UUID
    chapter_page_id: UUID
    processing_run_id: UUID | None = None
    version: int = Field(ge=1)
    panels: list[ReviewedPanel] = Field(default_factory=list)
    regions: list[ReviewedRegion] = Field(default_factory=list)
    notes: str | None = None
    updated_by: str | None = Field(default=None, max_length=128)
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)


class PageReviewRevision(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: UUID
    review_id: UUID
    version: int = Field(ge=1)
    processing_run_id: UUID | None = None
    panels: list[ReviewedPanel] = Field(default_factory=list)
    regions: list[ReviewedRegion] = Field(default_factory=list)
    notes: str | None = None
    updated_by: str | None = Field(default=None, max_length=128)
    created_at: datetime = Field(default_factory=utc_now)
