from __future__ import annotations

import shutil
import tempfile
from pathlib import Path
from uuid import UUID

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from fastapi.responses import FileResponse

from manhwa_ocr.domain.models import (
    ImportChapterRequest,
    InvalidImageError,
    PersistenceError,
)
from manhwa_ocr.interfaces.api.deps import ApiContainer, get_container
from manhwa_ocr.interfaces.api.schemas import (
    ChapterCreateRequest,
    ChapterImportResponse,
    ChapterPageResponse,
    ChapterResponse,
    PaginatedPagesResponse,
    ProjectCreateRequest,
    ProjectResponse,
    SourceImageResponse,
)

router = APIRouter(tags=["catalog"])
_ALLOWED_IMAGE_EXT = {".png", ".jpg", ".jpeg", ".webp"}


@router.get("/projects", response_model=list[ProjectResponse])
def list_projects(container: ApiContainer = Depends(get_container)) -> list[ProjectResponse]:
    return [ProjectResponse.model_validate(p) for p in container.catalog().list_projects()]


@router.post("/projects", response_model=ProjectResponse, status_code=status.HTTP_201_CREATED)
def create_project(
    payload: ProjectCreateRequest,
    container: ApiContainer = Depends(get_container),
) -> ProjectResponse:
    project = container.catalog().create_project(
        name=payload.name,
        slug=payload.slug,
        description=payload.description,
    )
    return ProjectResponse.model_validate(project)


@router.get("/projects/{project_id}", response_model=ProjectResponse)
def get_project(
    project_id: UUID,
    container: ApiContainer = Depends(get_container),
) -> ProjectResponse:
    with container.uow_factory() as uow:
        project = uow.projects.get_by_id(project_id)
    if project is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found.")
    return ProjectResponse.model_validate(project)


@router.get("/projects/{project_id}/chapters", response_model=list[ChapterResponse])
def list_chapters(
    project_id: UUID,
    container: ApiContainer = Depends(get_container),
) -> list[ChapterResponse]:
    return [
        ChapterResponse.model_validate(c) for c in container.catalog().list_chapters(project_id)
    ]


@router.post(
    "/projects/{project_id}/chapters",
    response_model=ChapterResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_chapter(
    project_id: UUID,
    payload: ChapterCreateRequest,
    container: ApiContainer = Depends(get_container),
) -> ChapterResponse:
    chapter = container.catalog().create_chapter(
        project_id=project_id,
        chapter_number=payload.chapter_number,
        title=payload.title,
    )
    return ChapterResponse.model_validate(chapter)


@router.get("/chapters/{chapter_id}", response_model=ChapterResponse)
def get_chapter(
    chapter_id: UUID,
    container: ApiContainer = Depends(get_container),
) -> ChapterResponse:
    with container.uow_factory() as uow:
        chapter = uow.chapters.get_by_id(chapter_id)
    if chapter is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Chapter not found.")
    return ChapterResponse.model_validate(chapter)


@router.get("/chapters/{chapter_id}/pages", response_model=PaginatedPagesResponse)
def list_chapter_pages(
    chapter_id: UUID,
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    container: ApiContainer = Depends(get_container),
) -> PaginatedPagesResponse:
    with container.uow_factory() as uow:
        chapter = uow.chapters.get_by_id(chapter_id)
        if chapter is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Chapter not found.")
        all_pages = uow.chapter_pages.list_by_chapter(chapter_id)
        reviews_by_page = {r.chapter_page_id: r for r in uow.reviews.list_by_chapter(chapter_id)}
        jobs = uow.batch_jobs.list_jobs(chapter_id=chapter_id)
        latest_items_by_page = {}
        for job in jobs:
            for item in uow.batch_jobs.list_items(job.id):
                if item.chapter_page_id not in latest_items_by_page:
                    latest_items_by_page[item.chapter_page_id] = item
        sliced = all_pages[offset : offset + limit]
        responses: list[ChapterPageResponse] = []
        for page in sliced:
            src = uow.source_images.get_by_id(page.source_image_id)
            if src is None:
                continue
            item = latest_items_by_page.get(page.id)
            review = reviews_by_page.get(page.id)
            pending_review_count = 0
            if item is not None and item.processing_run_id is not None:
                snap = uow.runs.get_run_snapshot(item.processing_run_id)
                pending_review_count = (
                    sum(1 for p in snap["panels"] if p["requires_review"])
                    + sum(1 for r in snap["text_regions"] if r["requires_review"])
                    + sum(1 for d in snap["dialogue_candidates"] if d["requires_review"])
                    + sum(1 for a in snap["text_associations"] if a["requires_review"])
                )
            responses.append(
                ChapterPageResponse(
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
                    latest_run_id=item.processing_run_id if item else None,
                    latest_item_status=item.status if item else None,
                    has_review=review is not None,
                    review_version=review.version if review is not None else 0,
                    pending_review_count=pending_review_count,
                    created_at=page.created_at,
                )
            )
    return PaginatedPagesResponse(items=responses, total=len(all_pages), limit=limit, offset=offset)


@router.post(
    "/chapters/{chapter_id}/import",
    response_model=ChapterImportResponse,
    status_code=status.HTTP_201_CREATED,
)
async def import_chapter_uploads(
    chapter_id: UUID,
    files: list[UploadFile] = File(...),
    container: ApiContainer = Depends(get_container),
) -> ChapterImportResponse:
    if not files:
        raise InvalidImageError("At least one image file or ZIP archive is required.")
    with container.uow_factory() as uow:
        chapter = uow.chapters.get_by_id(chapter_id)
    if chapter is None:
        raise PersistenceError(f"Chapter not found: {chapter_id}")

    with tempfile.TemporaryDirectory(prefix="manhwa_upload_") as tmp_dir:
        tmp_path = Path(tmp_dir)
        saved_paths: list[Path] = []
        zip_files: list[Path] = []
        for idx, upload in enumerate(files):
            raw_name = Path(upload.filename or f"upload_{idx}").name
            if not raw_name or raw_name in {".", ".."}:
                raise InvalidImageError("Invalid uploaded filename.")
            suffix = Path(raw_name).suffix.lower()
            if suffix == ".zip":
                dest = tmp_path / raw_name
                with dest.open("wb") as handle:
                    shutil.copyfileobj(upload.file, handle)
                zip_files.append(dest)
            elif suffix in _ALLOWED_IMAGE_EXT:
                dest = tmp_path / raw_name
                if dest.exists():
                    raise InvalidImageError(f"Duplicate uploaded filename: {raw_name}")
                with dest.open("wb") as handle:
                    shutil.copyfileobj(upload.file, handle)
                saved_paths.append(dest)
            else:
                raise InvalidImageError(
                    f"Unsupported upload extension for '{raw_name}'. Allowed: PNG, JPEG, WebP, ZIP."
                )

        if zip_files and (len(zip_files) > 1 or saved_paths):
            raise InvalidImageError("Upload either a single ZIP archive or image files.")

        request = (
            ImportChapterRequest(
                project_id=chapter.project_id,
                chapter_id=chapter.id,
                storage_root=container.storage_root,
                zip_path=zip_files[0],
            )
            if zip_files
            else ImportChapterRequest(
                project_id=chapter.project_id,
                chapter_id=chapter.id,
                storage_root=container.storage_root,
                files=tuple(saved_paths),
            )
        )
        result = container.importer().execute(request)

    return ChapterImportResponse(
        chapter_id=result.chapter_id,
        source_kind=result.source_kind,
        pages_total=result.pages_total,
        pages_imported=result.pages_imported,
        pages_skipped_existing=result.pages_skipped_existing,
        duplicates_detected=result.duplicates_detected,
    )


@router.get("/images/{image_id}", response_model=SourceImageResponse)
def get_image_metadata(
    image_id: UUID,
    container: ApiContainer = Depends(get_container),
) -> SourceImageResponse:
    with container.uow_factory() as uow:
        img = uow.source_images.get_by_id(image_id)
    if img is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Image not found.")
    return SourceImageResponse(
        id=img.id,
        chapter_id=img.chapter_id,
        filename=img.filename,
        sha256=img.sha256,
        image_format=img.image_format,
        width=img.width,
        height=img.height,
        created_at=img.created_at,
        content_url=f"/api/v1/images/{img.id}/content",
    )


@router.get("/images/{image_id}/content")
def get_image_content(
    image_id: UUID,
    container: ApiContainer = Depends(get_container),
) -> FileResponse:
    with container.uow_factory() as uow:
        img = uow.source_images.get_by_id(image_id)
    if img is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Image not found.")
    path = container.resolve_safe_storage_file(img.relative_path)
    media_type = {
        "PNG": "image/png",
        "JPEG": "image/jpeg",
        "WEBP": "image/webp",
    }.get(img.image_format.upper(), "application/octet-stream")
    return FileResponse(path, media_type=media_type, filename=img.filename)
