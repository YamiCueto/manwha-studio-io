from __future__ import annotations

import json
from datetime import UTC, datetime
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from manhwa_ocr.domain.models.review import (
    ConcurrencyConflictError,
    PageReview,
    PageReviewRevision,
    ReviewedPanel,
    ReviewedRegion,
)
from manhwa_ocr.infrastructure.database.orm import PageReviewOrm, PageReviewRevisionOrm


def _now_naive() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def _from_naive_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def page_review_from_orm(row: PageReviewOrm) -> PageReview:
    return PageReview(
        id=UUID(row.id),
        project_id=UUID(row.project_id),
        chapter_id=UUID(row.chapter_id),
        chapter_page_id=UUID(row.chapter_page_id),
        processing_run_id=UUID(row.processing_run_id) if row.processing_run_id else None,
        version=row.version,
        panels=[ReviewedPanel.model_validate(item) for item in json.loads(row.panels_json)],
        regions=[ReviewedRegion.model_validate(item) for item in json.loads(row.regions_json)],
        notes=row.notes,
        updated_by=row.updated_by,
        created_at=_from_naive_utc(row.created_at),
        updated_at=_from_naive_utc(row.updated_at),
    )


def page_review_revision_from_orm(row: PageReviewRevisionOrm) -> PageReviewRevision:
    return PageReviewRevision(
        id=UUID(row.id),
        review_id=UUID(row.review_id),
        version=row.version,
        processing_run_id=UUID(row.processing_run_id) if row.processing_run_id else None,
        panels=[ReviewedPanel.model_validate(item) for item in json.loads(row.panels_json)],
        regions=[ReviewedRegion.model_validate(item) for item in json.loads(row.regions_json)],
        notes=row.notes,
        updated_by=row.updated_by,
        created_at=_from_naive_utc(row.created_at),
    )


class SqlAlchemyPageReviewRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def get_by_chapter_page(self, chapter_page_id: UUID) -> PageReview | None:
        stmt = select(PageReviewOrm).where(PageReviewOrm.chapter_page_id == str(chapter_page_id))
        row = self._session.scalars(stmt).first()
        return page_review_from_orm(row) if row is not None else None

    def list_by_chapter(self, chapter_id: UUID) -> list[PageReview]:
        stmt = select(PageReviewOrm).where(PageReviewOrm.chapter_id == str(chapter_id))
        return [page_review_from_orm(row) for row in self._session.scalars(stmt).all()]

    def list_revisions(self, review_id: UUID) -> list[PageReviewRevision]:
        stmt = (
            select(PageReviewRevisionOrm)
            .where(PageReviewRevisionOrm.review_id == str(review_id))
            .order_by(PageReviewRevisionOrm.version.desc())
        )
        return [page_review_revision_from_orm(row) for row in self._session.scalars(stmt).all()]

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
    ) -> PageReview:
        now = _now_naive()
        panels_json = json.dumps(
            [item.model_dump(mode="json") for item in panels], ensure_ascii=False
        )
        regions_json = json.dumps(
            [item.model_dump(mode="json") for item in regions], ensure_ascii=False
        )
        stmt = (
            select(PageReviewOrm)
            .where(PageReviewOrm.chapter_page_id == str(chapter_page_id))
            .with_for_update()
        )
        existing = self._session.scalars(stmt).first()
        if existing is None:
            if expected_version != 0:
                raise ConcurrencyConflictError(
                    f"Expected review version {expected_version}, but no review exists yet "
                    f"for page '{chapter_page_id}'."
                )
            review_id = str(uuid4())
            existing = PageReviewOrm(
                id=review_id,
                project_id=str(project_id),
                chapter_id=str(chapter_id),
                chapter_page_id=str(chapter_page_id),
                processing_run_id=str(processing_run_id) if processing_run_id else None,
                version=1,
                panels_json=panels_json,
                regions_json=regions_json,
                notes=notes,
                updated_by=updated_by,
                created_at=now,
                updated_at=now,
            )
            self._session.add(existing)
            try:
                self._session.flush()
            except IntegrityError as exc:
                raise ConcurrencyConflictError(
                    f"Concurrent creation conflict for review on page '{chapter_page_id}'."
                ) from exc
        else:
            if existing.version != expected_version:
                raise ConcurrencyConflictError(
                    f"Review version conflict for page '{chapter_page_id}': "
                    f"expected {expected_version}, current {existing.version}."
                )
            existing.version = existing.version + 1
            existing.processing_run_id = (
                str(processing_run_id) if processing_run_id else existing.processing_run_id
            )
            existing.panels_json = panels_json
            existing.regions_json = regions_json
            existing.notes = notes
            existing.updated_by = updated_by
            existing.updated_at = now
            self._session.flush()

        revision = PageReviewRevisionOrm(
            id=str(uuid4()),
            review_id=existing.id,
            version=existing.version,
            processing_run_id=existing.processing_run_id,
            panels_json=panels_json,
            regions_json=regions_json,
            notes=notes,
            updated_by=updated_by,
            created_at=now,
        )
        self._session.add(revision)
        self._session.flush()
        return page_review_from_orm(existing)
