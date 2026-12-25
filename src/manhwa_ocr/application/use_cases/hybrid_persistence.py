from __future__ import annotations

import hashlib
import mimetypes
from pathlib import Path
from uuid import UUID, uuid4

from manhwa_ocr.application.use_cases.extract_text import ExtractionArtifacts
from manhwa_ocr.application.use_cases.segment_panels import SegmentationArtifacts
from manhwa_ocr.domain.models import (
    SCHEMA_VERSION,
    SEGMENTATION_SCHEMA_VERSION,
    Artifact,
    Chapter,
    PersistenceError,
    ProcessingRun,
    Project,
    RunKind,
    RunStatus,
    SourceImage,
    StoredDialogueCandidate,
    StoredPanel,
    StoredTextAssociation,
    StoredTextRegion,
)
from manhwa_ocr.domain.ports import ImageReader, UnitOfWork


def _sha256_file(path: Path) -> tuple[str, int]:
    digest = hashlib.sha256()
    total = 0
    with path.open("rb") as handle:
        while chunk := handle.read(65536):
            digest.update(chunk)
            total += len(chunk)
    return digest.hexdigest(), total


def _make_artifact(run_id: UUID, artifact_type: str, file_path: Path, base_dir: Path) -> Artifact:
    if not file_path.is_file():
        raise PersistenceError(f"Required artifact is missing: {file_path}")
    root_resolved = base_dir.expanduser().resolve()
    target_resolved = file_path.expanduser().resolve()
    try:
        relative_path = target_resolved.relative_to(root_resolved).as_posix()
    except ValueError as exc:
        raise PersistenceError(
            f"Artifact path '{target_resolved}' escapes STORAGE_ROOT '{root_resolved}'."
        ) from exc
    sha256, size_bytes = _sha256_file(target_resolved)
    mime_type, _ = mimetypes.guess_type(target_resolved.name)
    return Artifact(
        id=uuid4(),
        run_id=run_id,
        artifact_type=artifact_type,
        relative_path=relative_path,
        sha256=sha256,
        size_bytes=size_bytes,
        mime_type=mime_type,
    )


class CatalogService:
    def __init__(self, uow_factory, image_reader: ImageReader) -> None:
        self._uow_factory = uow_factory
        self._image_reader = image_reader

    def create_project(self, *, name: str, slug: str, description: str | None = None) -> Project:
        project = Project(id=uuid4(), name=name, slug=slug, description=description)
        with self._uow_factory() as uow:
            existing = uow.projects.get_by_slug(slug)
            if existing is not None:
                raise PersistenceError(f"Project with slug '{slug}' already exists.")
            uow.projects.add(project)
            uow.commit()
        return project

    def list_projects(self) -> list[Project]:
        with self._uow_factory() as uow:
            return uow.projects.list_all()

    def create_chapter(
        self,
        *,
        project_id: UUID,
        chapter_number: str,
        title: str | None = None,
    ) -> Chapter:
        chapter = Chapter(
            id=uuid4(),
            project_id=project_id,
            chapter_number=chapter_number,
            title=title,
        )
        with self._uow_factory() as uow:
            if uow.projects.get_by_id(project_id) is None:
                raise PersistenceError(f"Project not found: {project_id}")
            uow.chapters.add(chapter)
            uow.commit()
        return chapter

    def list_chapters(self, project_id: UUID) -> list[Chapter]:
        with self._uow_factory() as uow:
            return uow.chapters.list_by_project(project_id)

    def register_image(
        self,
        *,
        chapter_id: UUID,
        image_path: Path,
        relative_path: str | None = None,
    ) -> SourceImage:
        loaded = self._image_reader.read(image_path)
        sha256, _ = _sha256_file(image_path)
        with self._uow_factory() as uow:
            if uow.chapters.get_by_id(chapter_id) is None:
                raise PersistenceError(f"Chapter not found: {chapter_id}")
            existing = uow.source_images.find_by_chapter_and_sha256(chapter_id, sha256)
            if existing is not None:
                return existing
            source_image = SourceImage(
                id=uuid4(),
                chapter_id=chapter_id,
                filename=loaded.filename,
                relative_path=relative_path,
                sha256=sha256,
                image_format=loaded.image_format,
                width=loaded.width,
                height=loaded.height,
            )
            uow.source_images.add(source_image)
            uow.commit()
            return source_image

    def validate_project_chapter(self, project_id: UUID, chapter_id: UUID) -> Chapter:
        with self._uow_factory() as uow:
            project = uow.projects.get_by_id(project_id)
            if project is None:
                raise PersistenceError(f"Project not found: {project_id}")
            chapter = uow.chapters.get_by_id(chapter_id)
            if chapter is None:
                raise PersistenceError(f"Chapter not found: {chapter_id}")
            if chapter.project_id != project_id:
                raise PersistenceError(
                    f"Chapter '{chapter_id}' does not belong to project '{project_id}'."
                )
            return chapter

    def list_runs_for_image(self, source_image_id: UUID) -> list[ProcessingRun]:
        with self._uow_factory() as uow:
            return uow.runs.list_by_image(source_image_id)


class HybridRunPersister:
    def __init__(self, uow_factory) -> None:
        self._uow_factory = uow_factory

    def create_pending_run(
        self,
        *,
        run_id: UUID,
        source_image_id: UUID,
        run_kind: RunKind,
        config_json: dict[str, object],
    ) -> ProcessingRun:
        schema_version = SCHEMA_VERSION if run_kind == RunKind.OCR else SEGMENTATION_SCHEMA_VERSION
        run = ProcessingRun(
            id=run_id,
            source_image_id=source_image_id,
            run_kind=run_kind,
            status=RunStatus.PENDING,
            schema_version=schema_version,
            config_json=config_json,
        )
        with self._uow_factory() as uow:
            uow.runs.add(run)
            uow.commit()
        return run

    def mark_running(self, run_id: UUID) -> None:
        with self._uow_factory() as uow:
            uow.runs.update_status(run_id, RunStatus.RUNNING)
            uow.commit()

    def mark_failed(
        self,
        run_id: UUID,
        error_message: str,
        *,
        owner_guard: tuple[UUID, str, int] | None = None,
    ) -> None:
        with self._uow_factory() as uow:
            if owner_guard is not None:
                job_id, worker_id, owner_generation = owner_guard
                uow.batch_jobs.assert_job_ownership(job_id, worker_id, owner_generation)
            uow.runs.assert_run_active(run_id)
            uow.runs.update_status(
                run_id,
                RunStatus.FAILED,
                error_message=error_message[:2000],
                require_active=True,
            )
            uow.commit()

    def complete_ocr_run(
        self,
        *,
        artifacts: ExtractionArtifacts,
        storage_root: Path,
        owner_guard: tuple[UUID, str, int] | None = None,
        batch_item_completion: tuple[UUID, int] | None = None,
    ) -> None:
        run_uuid = UUID(artifacts.run_id)
        result = artifacts.result
        stored_regions = [
            StoredTextRegion(
                id=uuid4(),
                run_id=run_uuid,
                local_id=region.id,
                reading_order=region.reading_order,
                text=region.text,
                confidence=region.confidence,
                polygon_json=region.polygon,
                region_type=region.type,
                speaker_id=region.speaker_id,
                requires_review=region.requires_review,
            )
            for region in result.regions
        ]
        artifact_rows = [
            _make_artifact(run_uuid, "ocr_json", artifacts.json_path, storage_root),
            _make_artifact(
                run_uuid, "annotated_image", artifacts.annotated_image_path, storage_root
            ),
        ]
        with self._uow_factory() as uow:
            self._commit_details(
                uow=uow,
                run_uuid=run_uuid,
                panels=[],
                text_regions=stored_regions,
                dialogue_candidates=[],
                text_associations=[],
                artifacts=artifact_rows,
                metrics_json=result.metrics.model_dump(mode="json"),
                warnings_json=[],
                engine_name=result.engine.name,
                engine_model=result.engine.model,
                engine_device=result.engine.device,
                engine_language=result.engine.language.value,
                owner_guard=owner_guard,
                batch_item_completion=batch_item_completion,
            )

    def complete_segmentation_run(
        self,
        *,
        artifacts: SegmentationArtifacts,
        storage_root: Path,
        owner_guard: tuple[UUID, str, int] | None = None,
        batch_item_completion: tuple[UUID, int] | None = None,
    ) -> None:
        run_uuid = UUID(artifacts.run_id)
        result = artifacts.result
        panel_uuid_by_local: dict[str, UUID] = {}
        stored_panels: list[StoredPanel] = []
        for panel in result.panels:
            panel_uuid = uuid4()
            panel_uuid_by_local[panel.id] = panel_uuid
            stored_panels.append(
                StoredPanel(
                    id=panel_uuid,
                    run_id=run_uuid,
                    local_id=panel.id,
                    reading_order=panel.reading_order,
                    x1=panel.bbox.x1,
                    y1=panel.bbox.y1,
                    x2=panel.bbox.x2,
                    y2=panel.bbox.y2,
                    confidence=panel.confidence,
                    detection_method=panel.detection_method,
                    has_clear_border=panel.has_clear_border,
                    requires_review=panel.requires_review,
                    crop_relative_path=panel.crop_path,
                )
            )

        dialogue_uuid_by_local: dict[str, UUID] = {}
        stored_dialogues: list[StoredDialogueCandidate] = []
        for cand in result.dialogue_candidates:
            cand_uuid = uuid4()
            dialogue_uuid_by_local[cand.id] = cand_uuid
            owner_panel_uuid = panel_uuid_by_local.get(cand.panel_id) if cand.panel_id else None
            stored_dialogues.append(
                StoredDialogueCandidate(
                    id=cand_uuid,
                    run_id=run_uuid,
                    panel_id=owner_panel_uuid,
                    local_id=cand.id,
                    kind=cand.kind.value,
                    x1=cand.bbox.x1,
                    y1=cand.bbox.y1,
                    x2=cand.bbox.x2,
                    y2=cand.bbox.y2,
                    local_x1=cand.local_bbox.x1 if cand.local_bbox else None,
                    local_y1=cand.local_bbox.y1 if cand.local_bbox else None,
                    local_x2=cand.local_bbox.x2 if cand.local_bbox else None,
                    local_y2=cand.local_bbox.y2 if cand.local_bbox else None,
                    confidence=cand.confidence,
                    detection_method=cand.detection_method,
                    requires_review=cand.requires_review,
                )
            )

        stored_regions: list[StoredTextRegion] = []
        stored_associations: list[StoredTextAssociation] = []
        for assoc in result.text_associations:
            region_uuid = uuid4()
            stored_regions.append(
                StoredTextRegion(
                    id=region_uuid,
                    run_id=run_uuid,
                    local_id=assoc.region_id,
                    reading_order=assoc.reading_order,
                    text=assoc.text,
                    confidence=assoc.confidence,
                    polygon_json=assoc.polygon,
                    region_type="unclassified",
                    speaker_id=None,
                    requires_review=assoc.requires_review,
                )
            )
            owner_panel_uuid = panel_uuid_by_local.get(assoc.panel_id) if assoc.panel_id else None
            dialogue_uuid = (
                dialogue_uuid_by_local.get(assoc.dialogue_candidate_id)
                if assoc.dialogue_candidate_id
                else None
            )
            stored_associations.append(
                StoredTextAssociation(
                    id=uuid4(),
                    run_id=run_uuid,
                    text_region_id=region_uuid,
                    panel_id=owner_panel_uuid,
                    dialogue_candidate_id=dialogue_uuid,
                    status=assoc.status.value,
                    reading_order=assoc.reading_order,
                    overlap_ratio=assoc.overlap_ratio,
                    global_x1=assoc.global_bbox.x1,
                    global_y1=assoc.global_bbox.y1,
                    global_x2=assoc.global_bbox.x2,
                    global_y2=assoc.global_bbox.y2,
                    local_x1=assoc.local_bbox.x1 if assoc.local_bbox else None,
                    local_y1=assoc.local_bbox.y1 if assoc.local_bbox else None,
                    local_x2=assoc.local_bbox.x2 if assoc.local_bbox else None,
                    local_y2=assoc.local_bbox.y2 if assoc.local_bbox else None,
                    local_polygon_json=assoc.local_polygon,
                    candidate_panel_local_ids_json=assoc.candidate_panel_ids,
                    requires_review=assoc.requires_review,
                )
            )

        artifact_rows = [
            _make_artifact(
                run_uuid, "segmentation_manifest", artifacts.manifest_path, storage_root
            ),
            _make_artifact(
                run_uuid, "annotated_image", artifacts.annotated_image_path, storage_root
            ),
        ]
        for panel_path in artifacts.panel_paths:
            artifact_rows.append(_make_artifact(run_uuid, "panel_crop", panel_path, storage_root))

        engine = result.engine
        with self._uow_factory() as uow:
            self._commit_details(
                uow=uow,
                run_uuid=run_uuid,
                panels=stored_panels,
                text_regions=stored_regions,
                dialogue_candidates=stored_dialogues,
                text_associations=stored_associations,
                artifacts=artifact_rows,
                metrics_json=result.metrics.model_dump(mode="json"),
                warnings_json=result.warnings,
                engine_name=engine.name if engine else None,
                engine_model=engine.model if engine else None,
                engine_device=engine.device if engine else None,
                engine_language=engine.language.value if engine else None,
                owner_guard=owner_guard,
                batch_item_completion=batch_item_completion,
            )

    @staticmethod
    def _commit_details(
        *,
        uow: UnitOfWork,
        run_uuid: UUID,
        panels: list[StoredPanel],
        text_regions: list[StoredTextRegion],
        dialogue_candidates: list[StoredDialogueCandidate],
        text_associations: list[StoredTextAssociation],
        artifacts: list[Artifact],
        metrics_json: dict[str, object],
        warnings_json: list[str],
        engine_name: str | None,
        engine_model: str | None,
        engine_device: str | None,
        engine_language: str | None,
        owner_guard: tuple[UUID, str, int] | None = None,
        batch_item_completion: tuple[UUID, int] | None = None,
    ) -> None:
        if owner_guard is not None:
            job_id, worker_id, owner_generation = owner_guard
            uow.batch_jobs.assert_job_ownership(job_id, worker_id, owner_generation)
        uow.runs.assert_run_active(run_uuid)
        uow.runs.save_run_details(
            panels=panels,
            text_regions=text_regions,
            dialogue_candidates=dialogue_candidates,
            text_associations=text_associations,
        )
        uow.artifacts.add_many(artifacts)
        uow.runs.update_status(
            run_uuid,
            RunStatus.COMPLETED,
            metrics_json=metrics_json,
            warnings_json=warnings_json,
            engine_name=engine_name,
            engine_model=engine_model,
            engine_device=engine_device,
            engine_language=engine_language,
            require_active=True,
        )
        if owner_guard is not None and batch_item_completion is not None:
            job_id, worker_id, owner_generation = owner_guard
            item_id, duration_ms = batch_item_completion
            uow.batch_jobs.mark_item_completed(
                item_id,
                processing_run_id=run_uuid,
                duration_ms=duration_ms,
                worker_id=worker_id,
                owner_generation=owner_generation,
            )
            uow.batch_jobs.refresh_job_progress(
                job_id,
                worker_id=worker_id,
                owner_generation=owner_generation,
            )
        uow.commit()
