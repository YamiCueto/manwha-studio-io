from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID

from manhwa_ocr.domain.models import (
    CHAPTER_MANIFEST_SCHEMA_VERSION,
    BatchItemStatus,
    BatchJobStatus,
    PersistenceError,
)


class ExportChapterUseCase:
    def __init__(self, *, uow_factory, storage_root: Path) -> None:
        self._uow_factory = uow_factory
        self._storage_root = storage_root.expanduser().resolve()

    def execute(
        self,
        *,
        chapter_id: UUID,
        job_id: UUID | None = None,
        output_path: Path | None = None,
    ) -> Path:
        with self._uow_factory() as uow:
            chapter = uow.chapters.get_by_id(chapter_id)
            if chapter is None:
                raise PersistenceError(f"Chapter not found: {chapter_id}")
            project = uow.projects.get_by_id(chapter.project_id)
            if project is None:
                raise PersistenceError(f"Project not found: {chapter.project_id}")

            pages = uow.chapter_pages.list_by_chapter(chapter_id)
            if job_id is not None:
                job = uow.batch_jobs.get_job(job_id)
                if job is None or job.chapter_id != chapter_id:
                    raise PersistenceError(f"BatchJob '{job_id}' not found for chapter.")
            else:
                jobs = uow.batch_jobs.list_jobs(chapter_id=chapter_id)
                job = jobs[0] if jobs else None

            items_by_page = (
                {item.chapter_page_id: item for item in uow.batch_jobs.list_items(job.id)}
                if job is not None
                else {}
            )
            reviews_by_page = {
                review.chapter_page_id: review for review in uow.reviews.list_by_chapter(chapter_id)
            }

            exported_pages: list[dict[str, object]] = []
            total_panels = 0
            total_regions = 0
            total_dialogues = 0
            total_pending_review = 0
            completed_pages = 0
            failed_pages = 0
            reviewed_pages = 0

            for page in pages:
                item = items_by_page.get(page.id)
                src = uow.source_images.get_by_id(page.source_image_id)
                run_id = item.processing_run_id if item is not None else None
                status = item.status.value if item is not None else "pending"
                if item is not None and item.status == BatchItemStatus.COMPLETED:
                    completed_pages += 1
                elif item is not None and item.status == BatchItemStatus.FAILED:
                    failed_pages += 1

                panels_data: list[dict[str, object]] = []
                regions_data: list[dict[str, object]] = []
                dialogues_data: list[dict[str, object]] = []
                assocs_data: list[dict[str, object]] = []
                artifacts_data: list[dict[str, object]] = []
                pending_review = 0

                if run_id is not None:
                    snapshot = uow.runs.get_run_snapshot(run_id)
                    panels_data = snapshot["panels"]
                    regions_data = snapshot["text_regions"]
                    dialogues_data = snapshot["dialogue_candidates"]
                    assocs_data = snapshot["text_associations"]
                    artifacts_data = [
                        {
                            "artifact_type": art.artifact_type,
                            "relative_path": art.relative_path,
                            "sha256": art.sha256,
                            "size_bytes": art.size_bytes,
                            "mime_type": art.mime_type,
                        }
                        for art in uow.artifacts.list_by_run(run_id)
                    ]
                    pending_review = (
                        sum(1 for p in panels_data if p["requires_review"])
                        + sum(1 for r in regions_data if r["requires_review"])
                        + sum(1 for d in dialogues_data if d["requires_review"])
                        + sum(1 for a in assocs_data if a["requires_review"])
                    )
                    total_panels += len(panels_data)
                    total_regions += len(regions_data)
                    total_dialogues += len(dialogues_data)
                    total_pending_review += pending_review

                review = reviews_by_page.get(page.id)
                if review is not None:
                    reviewed_pages += 1

                exported_pages.append(
                    {
                        "page_number": page.page_number,
                        "chapter_page_id": str(page.id),
                        "original_filename": page.original_filename,
                        "source_image_id": str(page.source_image_id),
                        "source_relative_path": src.relative_path if src else None,
                        "is_duplicate": page.is_duplicate,
                        "status": status,
                        "attempts": item.attempts if item else 0,
                        "processing_run_id": str(run_id) if run_id else None,
                        "error_message": item.error_message if item else None,
                        "pending_review_count": pending_review,
                        "has_review": review is not None,
                        "review_version": review.version if review is not None else 0,
                        "panels": panels_data,
                        "text_regions": regions_data,
                        "dialogue_candidates": dialogues_data,
                        "text_associations": assocs_data,
                        "artifacts": artifacts_data,
                        "review": (
                            {
                                "id": str(review.id),
                                "version": review.version,
                                "processing_run_id": (
                                    str(review.processing_run_id)
                                    if review.processing_run_id
                                    else None
                                ),
                                "panels": [p.model_dump(mode="json") for p in review.panels],
                                "regions": [r.model_dump(mode="json") for r in review.regions],
                                "notes": review.notes,
                                "updated_by": review.updated_by,
                                "updated_at": review.updated_at.isoformat(),
                            }
                            if review is not None
                            else None
                        ),
                    }
                )

        is_partial = (
            job is None
            or job.status
            in {BatchJobStatus.PARTIAL, BatchJobStatus.CANCELLED, BatchJobStatus.INTERRUPTED}
            or failed_pages > 0
            or completed_pages < len(pages)
        )
        manifest = {
            "schema_version": CHAPTER_MANIFEST_SCHEMA_VERSION,
            "exported_at": datetime.now(UTC).isoformat(),
            "project": {
                "id": str(project.id),
                "name": project.name,
                "slug": project.slug,
            },
            "chapter": {
                "id": str(chapter.id),
                "chapter_number": chapter.chapter_number,
                "title": chapter.title,
            },
            "job": (
                {
                    "id": str(job.id),
                    "mode": job.mode.value,
                    "status": job.status.value,
                    "config": job.config_json,
                }
                if job is not None
                else None
            ),
            "is_partial": is_partial,
            "aggregated_metrics": {
                "total_pages": len(pages),
                "completed_pages": completed_pages,
                "failed_pages": failed_pages,
                "duplicate_pages": sum(1 for p in pages if p.is_duplicate),
                "panels_detected": total_panels,
                "text_regions_detected": total_regions,
                "dialogue_candidates_detected": total_dialogues,
                "pending_review_items": total_pending_review,
                "reviewed_pages": reviewed_pages,
            },
            "pages": exported_pages,
        }

        if output_path is None:
            exports_dir = (
                self._storage_root
                / "projects"
                / str(project.id)
                / "chapters"
                / str(chapter.id)
                / "exports"
            )
            suffix = str(job.id) if job is not None else "latest"
            target = exports_dir / f"chapter_manifest_{suffix}.json"
        else:
            target = output_path

        target.parent.mkdir(parents=True, exist_ok=True)
        tmp = target.with_suffix(f"{target.suffix}.tmp")
        tmp.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        tmp.replace(target)
        return target
