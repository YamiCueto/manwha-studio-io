from __future__ import annotations

import json
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status

from manhwa_ocr.interfaces.api.deps import ApiContainer, get_container
from manhwa_ocr.interfaces.api.schemas import (
    ArtifactResponse,
    ChapterExportResponse,
    ChapterPageResponse,
    PageEditorPayloadResponse,
    PageReviewResponse,
    PageReviewRevisionResponse,
    ProcessingRunDetailResponse,
    ProcessingRunResponse,
    SavePageReviewRequest,
    SourceImageResponse,
)

router = APIRouter(tags=["reviews"])


def _find_page_and_chapter(container: ApiContainer, chapter_page_id: UUID):
    with container.uow_factory() as uow:
        from sqlalchemy import select

        from manhwa_ocr.infrastructure.database.orm import ChapterPageOrm

        row = uow._session.scalars(
            select(ChapterPageOrm).where(ChapterPageOrm.id == str(chapter_page_id))
        ).first()
        if row is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Page not found.")
        chapter = uow.chapters.get_by_id(UUID(row.chapter_id))
        if chapter is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Chapter not found.")
        pages = uow.chapter_pages.list_by_chapter(chapter.id)
        page = next((p for p in pages if p.id == chapter_page_id), None)
        if page is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Page not found.")
        src = uow.source_images.get_by_id(page.source_image_id)
        if src is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Image not found.")
        return chapter, page, src


@router.get("/pages/{chapter_page_id}/editor", response_model=PageEditorPayloadResponse)
def get_page_editor_payload(
    chapter_page_id: UUID,
    container: ApiContainer = Depends(get_container),
) -> PageEditorPayloadResponse:
    chapter, page, src = _find_page_and_chapter(container, chapter_page_id)
    with container.uow_factory() as uow:
        review = uow.reviews.get_by_chapter_page(chapter_page_id)
        jobs = uow.batch_jobs.list_jobs(chapter_id=chapter.id)
        latest_item = None
        for job in jobs:
            for item in uow.batch_jobs.list_items(job.id):
                if item.chapter_page_id == page.id and item.processing_run_id is not None:
                    latest_item = item
                    break
            if latest_item is not None:
                break
        latest_run_detail: ProcessingRunDetailResponse | None = None
        pending_review_count = 0
        if latest_item is not None and latest_item.processing_run_id is not None:
            run = uow.runs.get_by_id(latest_item.processing_run_id)
            if run is not None:
                snap = uow.runs.get_run_snapshot(run.id)
                arts = uow.artifacts.list_by_run(run.id)
                pending_review_count = (
                    sum(1 for p in snap["panels"] if p["requires_review"])
                    + sum(1 for r in snap["text_regions"] if r["requires_review"])
                    + sum(1 for d in snap["dialogue_candidates"] if d["requires_review"])
                    + sum(1 for a in snap["text_associations"] if a["requires_review"])
                )
                base = ProcessingRunResponse.model_validate(run).model_dump()
                latest_run_detail = ProcessingRunDetailResponse(
                    **base,
                    panels=snap["panels"],
                    text_regions=snap["text_regions"],
                    dialogue_candidates=snap["dialogue_candidates"],
                    text_associations=snap["text_associations"],
                    artifacts=[
                        ArtifactResponse(
                            id=a.id,
                            run_id=a.run_id,
                            artifact_type=a.artifact_type,
                            sha256=a.sha256,
                            size_bytes=a.size_bytes,
                            mime_type=a.mime_type,
                            created_at=a.created_at,
                            content_url=f"/api/v1/artifacts/{a.id}/content",
                        )
                        for a in arts
                    ],
                )
        elif review is None:
            runs = uow.runs.list_by_image(src.id)
            if runs:
                run = runs[0]
                snap = uow.runs.get_run_snapshot(run.id)
                arts = uow.artifacts.list_by_run(run.id)
                base = ProcessingRunResponse.model_validate(run).model_dump()
                latest_run_detail = ProcessingRunDetailResponse(
                    **base,
                    panels=snap["panels"],
                    text_regions=snap["text_regions"],
                    dialogue_candidates=snap["dialogue_candidates"],
                    text_associations=snap["text_associations"],
                    artifacts=[
                        ArtifactResponse(
                            id=a.id,
                            run_id=a.run_id,
                            artifact_type=a.artifact_type,
                            sha256=a.sha256,
                            size_bytes=a.size_bytes,
                            mime_type=a.mime_type,
                            created_at=a.created_at,
                            content_url=f"/api/v1/artifacts/{a.id}/content",
                        )
                        for a in arts
                    ],
                )

    return PageEditorPayloadResponse(
        page=ChapterPageResponse(
            id=page.id,
            chapter_id=page.chapter_id,
            source_image_id=page.source_image_id,
            page_number=page.page_number,
            original_filename=page.original_filename,
            source_kind=page.source_kind,
            is_duplicate=page.is_duplicate,
            width=src.width,
            height=src.height,
            image_format=src.image_format,
            image_url=f"/api/v1/images/{src.id}/content",
            latest_run_id=latest_run_detail.id if latest_run_detail else None,
            latest_item_status=latest_item.status if latest_item else None,
            has_review=review is not None,
            review_version=review.version if review is not None else 0,
            pending_review_count=pending_review_count,
            created_at=page.created_at,
        ),
        image=SourceImageResponse(
            id=src.id,
            chapter_id=src.chapter_id,
            filename=src.filename,
            sha256=src.sha256,
            image_format=src.image_format,
            width=src.width,
            height=src.height,
            created_at=src.created_at,
            content_url=f"/api/v1/images/{src.id}/content",
        ),
        latest_run=latest_run_detail,
        review=PageReviewResponse.model_validate(review) if review else None,
    )


@router.get("/pages/{chapter_page_id}/review", response_model=PageReviewResponse | None)
def get_page_review(
    chapter_page_id: UUID,
    container: ApiContainer = Depends(get_container),
) -> PageReviewResponse | None:
    _find_page_and_chapter(container, chapter_page_id)
    with container.uow_factory() as uow:
        review = uow.reviews.get_by_chapter_page(chapter_page_id)
    return PageReviewResponse.model_validate(review) if review else None


@router.put("/pages/{chapter_page_id}/review", response_model=PageReviewResponse)
def save_page_review(
    chapter_page_id: UUID,
    payload: SavePageReviewRequest,
    container: ApiContainer = Depends(get_container),
) -> PageReviewResponse:
    chapter, page, _ = _find_page_and_chapter(container, chapter_page_id)
    with container.uow_factory() as uow:
        saved = uow.reviews.save_with_optimistic_lock(
            project_id=chapter.project_id,
            chapter_id=chapter.id,
            chapter_page_id=page.id,
            processing_run_id=payload.processing_run_id,
            expected_version=payload.expected_version,
            panels=payload.panels,
            regions=payload.regions,
            notes=payload.notes,
            updated_by=payload.updated_by,
        )
        uow.commit()
    return PageReviewResponse.model_validate(saved)


@router.get(
    "/pages/{chapter_page_id}/review/history",
    response_model=list[PageReviewRevisionResponse],
)
def list_review_history(
    chapter_page_id: UUID,
    container: ApiContainer = Depends(get_container),
) -> list[PageReviewRevisionResponse]:
    _find_page_and_chapter(container, chapter_page_id)
    with container.uow_factory() as uow:
        review = uow.reviews.get_by_chapter_page(chapter_page_id)
        if review is None:
            return []
        revisions = uow.reviews.list_revisions(review.id)
    return [PageReviewRevisionResponse.model_validate(r) for r in revisions]


@router.post("/chapters/{chapter_id}/export", response_model=ChapterExportResponse)
def export_chapter(
    chapter_id: UUID,
    job_id: UUID | None = Query(default=None),
    container: ApiContainer = Depends(get_container),
) -> ChapterExportResponse:
    target = container.exporter().execute(chapter_id=chapter_id, job_id=job_id)
    manifest = json.loads(target.read_text(encoding="utf-8"))
    return ChapterExportResponse(
        chapter_id=chapter_id,
        job_id=UUID(manifest["job"]["id"]) if manifest.get("job") else None,
        manifest_filename=target.name,
        is_partial=bool(manifest.get("is_partial", True)),
        manifest=manifest,
    )
