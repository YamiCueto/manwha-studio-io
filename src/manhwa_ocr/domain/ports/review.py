from __future__ import annotations

from typing import Protocol
from uuid import UUID

from manhwa_ocr.domain.models.review import (
    PageReview,
    PageReviewRevision,
    ReviewedPanel,
    ReviewedRegion,
)


class PageReviewRepository(Protocol):
    def get_by_chapter_page(self, chapter_page_id: UUID) -> PageReview | None: ...

    def list_by_chapter(self, chapter_id: UUID) -> list[PageReview]: ...

    def list_revisions(self, review_id: UUID) -> list[PageReviewRevision]: ...

    def save_with_optimistic_lock(
        self,
        *,
        project_id: UUID,
        chapter_id: UUID,
        chapter_page_id: UUID,
        processing_run_id: UUID | None,
        expected_version: int,
        panels: list[ReviewedPanel],
        regions: list[ReviewedRegion],
        notes: str | None = None,
        updated_by: str | None = None,
    ) -> PageReview: ...
