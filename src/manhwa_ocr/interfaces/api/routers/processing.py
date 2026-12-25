from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import FileResponse

from manhwa_ocr.application.use_cases import BatchExecutionOptions
from manhwa_ocr.domain.models import BatchJobStatus
from manhwa_ocr.interfaces.api.deps import ApiContainer, get_container
from manhwa_ocr.interfaces.api.schemas import (
    ArtifactResponse,
    BatchJobDetailResponse,
    BatchJobItemResponse,
    BatchJobResponse,
    JobActionResponse,
    JobCreateRequest,
    PaginatedJobsResponse,
    ProcessingRunDetailResponse,
    ProcessingRunResponse,
    RecoverResponse,
)

router = APIRouter(tags=["processing"])


@router.get("/jobs", response_model=PaginatedJobsResponse)
def list_jobs(
    chapter_id: UUID | None = Query(default=None),
    job_status: BatchJobStatus | None = Query(default=None, alias="status"),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    container: ApiContainer = Depends(get_container),
) -> PaginatedJobsResponse:
    with container.uow_factory() as uow:
        jobs = uow.batch_jobs.list_jobs(chapter_id=chapter_id, status=job_status)
    sliced = jobs[offset : offset + limit]
    return PaginatedJobsResponse(
        items=[BatchJobResponse.model_validate(j) for j in sliced],
        total=len(jobs),
        limit=limit,
        offset=offset,
    )


@router.post("/jobs", response_model=BatchJobResponse, status_code=status.HTTP_202_ACCEPTED)
def create_job(
    payload: JobCreateRequest,
    container: ApiContainer = Depends(get_container),
) -> BatchJobResponse:
    options = BatchExecutionOptions(
        mode=payload.mode,
        language=payload.language,
        reading_order=payload.reading_order,
        min_confidence=payload.min_confidence,
        offline=payload.offline,
    )
    job = container.batch_controller().create_job(
        project_id=payload.project_id,
        chapter_id=payload.chapter_id,
        options=options,
    )
    return BatchJobResponse.model_validate(job)


@router.get("/jobs/{job_id}", response_model=BatchJobDetailResponse)
def get_job(
    job_id: UUID,
    container: ApiContainer = Depends(get_container),
) -> BatchJobDetailResponse:
    with container.uow_factory() as uow:
        job = uow.batch_jobs.get_job(job_id)
        if job is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job not found.")
        items = uow.batch_jobs.list_items(job_id)
    base = BatchJobResponse.model_validate(job).model_dump()
    return BatchJobDetailResponse(
        **base,
        items=[BatchJobItemResponse.model_validate(item) for item in items],
    )


@router.post("/jobs/{job_id}/cancel", response_model=JobActionResponse)
def cancel_job(
    job_id: UUID,
    container: ApiContainer = Depends(get_container),
) -> JobActionResponse:
    ok = container.batch_controller().cancel_job(job_id)
    return JobActionResponse(
        job_id=job_id,
        status="cancel_requested" if ok else "not_cancellable",
        message=(
            "Cooperative cancellation requested." if ok else "Job is not in a cancellable state."
        ),
    )


@router.post(
    "/jobs/{job_id}/resume",
    response_model=BatchJobResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
def resume_job(
    job_id: UUID,
    include_cancelled: bool = Query(default=True),
    container: ApiContainer = Depends(get_container),
) -> BatchJobResponse:
    job = container.batch_controller().enqueue_resume(job_id, include_cancelled=include_cancelled)
    return BatchJobResponse.model_validate(job)


@router.post(
    "/jobs/{job_id}/retry",
    response_model=BatchJobResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
def retry_job(
    job_id: UUID,
    include_completed: bool = Query(default=False),
    container: ApiContainer = Depends(get_container),
) -> BatchJobResponse:
    job = container.batch_controller().enqueue_retry(job_id, include_completed=include_completed)
    return BatchJobResponse.model_validate(job)


@router.post("/jobs/{job_id}/recover", response_model=RecoverResponse)
def recover_job(
    job_id: UUID,
    container: ApiContainer = Depends(get_container),
) -> RecoverResponse:
    reconciled = container.batch_controller().reconcile_orphaned_runs(job_id)
    return RecoverResponse(job_id=job_id, reconciled_items=reconciled)


@router.get("/images/{image_id}/runs", response_model=list[ProcessingRunResponse])
def list_image_runs(
    image_id: UUID,
    container: ApiContainer = Depends(get_container),
) -> list[ProcessingRunResponse]:
    with container.uow_factory() as uow:
        runs = uow.runs.list_by_image(image_id)
    return [ProcessingRunResponse.model_validate(r) for r in runs]


@router.get("/runs/{run_id}", response_model=ProcessingRunDetailResponse)
def get_run_detail(
    run_id: UUID,
    container: ApiContainer = Depends(get_container),
) -> ProcessingRunDetailResponse:
    with container.uow_factory() as uow:
        run = uow.runs.get_by_id(run_id)
        if run is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Run not found.")
        snap = uow.runs.get_run_snapshot(run_id)
        arts = uow.artifacts.list_by_run(run_id)
    base = ProcessingRunResponse.model_validate(run).model_dump()
    return ProcessingRunDetailResponse(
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


@router.get("/artifacts/{artifact_id}/content")
def get_artifact_content(
    artifact_id: UUID,
    container: ApiContainer = Depends(get_container),
) -> FileResponse:
    with container.uow_factory() as uow:
        artifact = uow.artifacts.get_by_id(artifact_id)
    if artifact is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Artifact not found.")
    path = container.resolve_safe_storage_file(artifact.relative_path)
    return FileResponse(
        path,
        media_type=artifact.mime_type or "application/octet-stream",
        filename=path.name,
    )
