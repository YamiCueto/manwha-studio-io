from __future__ import annotations

import json
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from manhwa_ocr.domain.models.errors import PersistenceError
from manhwa_ocr.domain.models.persistence import (
    Artifact,
    Chapter,
    ProcessingRun,
    Project,
    RunStatus,
    SourceImage,
    StoredDialogueCandidate,
    StoredPanel,
    StoredTextAssociation,
    StoredTextRegion,
)
from manhwa_ocr.infrastructure.database.mappers import (
    artifact_from_orm,
    artifact_to_orm,
    association_to_orm,
    chapter_from_orm,
    chapter_to_orm,
    dialogue_to_orm,
    panel_to_orm,
    project_from_orm,
    project_to_orm,
    run_from_orm,
    run_to_orm,
    source_image_from_orm,
    source_image_to_orm,
    text_region_to_orm,
)
from manhwa_ocr.infrastructure.database.orm import (
    ArtifactOrm,
    ChapterOrm,
    DialogueCandidateOrm,
    PanelOrm,
    ProcessingRunOrm,
    ProjectOrm,
    SourceImageOrm,
    TextAssociationOrm,
    TextRegionOrm,
)


class SqlAlchemyProjectRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def add(self, project: Project) -> None:
        self._session.add(project_to_orm(project))

    def get_by_id(self, project_id: UUID) -> Project | None:
        row = self._session.get(ProjectOrm, str(project_id))
        return project_from_orm(row) if row is not None else None

    def get_by_slug(self, slug: str) -> Project | None:
        stmt = select(ProjectOrm).where(ProjectOrm.slug == slug)
        row = self._session.scalars(stmt).first()
        return project_from_orm(row) if row is not None else None

    def update(self, project: Project) -> None:
        row = self._session.get(ProjectOrm, str(project.id))
        if row is None:
            raise LookupError(f"Project not found: {project.id}")
        row.name = project.name
        row.slug = project.slug
        row.description = project.description
        row.updated_at = datetime.now(UTC).replace(tzinfo=None)

    def delete(self, project_id: UUID) -> bool:
        row = self._session.get(ProjectOrm, str(project_id))
        if row is None:
            return False
        self._session.delete(row)
        return True

    def list_all(self) -> list[Project]:
        stmt = select(ProjectOrm).order_by(ProjectOrm.created_at.asc(), ProjectOrm.slug.asc())
        return [project_from_orm(row) for row in self._session.scalars(stmt).all()]


class SqlAlchemyChapterRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def add(self, chapter: Chapter) -> None:
        self._session.add(chapter_to_orm(chapter))

    def get_by_id(self, chapter_id: UUID) -> Chapter | None:
        row = self._session.get(ChapterOrm, str(chapter_id))
        return chapter_from_orm(row) if row is not None else None

    def list_by_project(self, project_id: UUID) -> list[Chapter]:
        stmt = (
            select(ChapterOrm)
            .where(ChapterOrm.project_id == str(project_id))
            .order_by(ChapterOrm.chapter_number.asc())
        )
        return [chapter_from_orm(row) for row in self._session.scalars(stmt).all()]


class SqlAlchemySourceImageRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def add(self, image: SourceImage) -> None:
        self._session.add(source_image_to_orm(image))

    def get_by_id(self, image_id: UUID) -> SourceImage | None:
        row = self._session.get(SourceImageOrm, str(image_id))
        return source_image_from_orm(row) if row is not None else None

    def find_by_chapter_and_sha256(self, chapter_id: UUID, sha256: str) -> SourceImage | None:
        stmt = select(SourceImageOrm).where(
            SourceImageOrm.chapter_id == str(chapter_id),
            SourceImageOrm.sha256 == sha256,
        )
        row = self._session.scalars(stmt).first()
        return source_image_from_orm(row) if row is not None else None

    def update_relative_path(self, image_id: UUID, relative_path: str) -> None:
        row = self._session.get(SourceImageOrm, str(image_id))
        if row is None:
            raise LookupError(f"SourceImage not found: {image_id}")
        row.relative_path = relative_path

    def list_by_chapter(self, chapter_id: UUID) -> list[SourceImage]:
        stmt = (
            select(SourceImageOrm)
            .where(SourceImageOrm.chapter_id == str(chapter_id))
            .order_by(SourceImageOrm.created_at.asc(), SourceImageOrm.filename.asc())
        )
        return [source_image_from_orm(row) for row in self._session.scalars(stmt).all()]


class SqlAlchemyProcessingRunRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def add(self, run: ProcessingRun) -> None:
        self._session.add(run_to_orm(run))

    def get_by_id(self, run_id: UUID) -> ProcessingRun | None:
        row = self._session.get(ProcessingRunOrm, str(run_id))
        return run_from_orm(row) if row is not None else None

    def assert_run_active(self, run_id: UUID) -> ProcessingRun:
        stmt = (
            select(ProcessingRunOrm).where(ProcessingRunOrm.id == str(run_id)).with_for_update()
        )
        row = self._session.scalars(stmt).first()
        if row is None:
            raise LookupError(f"ProcessingRun not found: {run_id}")
        if row.status not in {RunStatus.PENDING.value, RunStatus.RUNNING.value}:
            raise PersistenceError(
                f"ProcessingRun '{run_id}' is finalized (status={row.status}) "
                f"and cannot be modified."
            )
        return run_from_orm(row)

    def update_status(
        self,
        run_id: UUID,
        status: RunStatus,
        *,
        error_message: str | None = None,
        metrics_json: dict[str, object] | None = None,
        warnings_json: list[str] | None = None,
        engine_name: str | None = None,
        engine_model: str | None = None,
        engine_device: str | None = None,
        engine_language: str | None = None,
        require_active: bool = False,
    ) -> None:
        if require_active:
            stmt = (
                select(ProcessingRunOrm)
                .where(ProcessingRunOrm.id == str(run_id))
                .with_for_update()
            )
            row = self._session.scalars(stmt).first()
        else:
            row = self._session.get(ProcessingRunOrm, str(run_id))
        if row is None:
            raise LookupError(f"ProcessingRun not found: {run_id}")
        if require_active and row.status not in {RunStatus.PENDING.value, RunStatus.RUNNING.value}:
            raise PersistenceError(
                f"ProcessingRun '{run_id}' is finalized (status={row.status}) "
                f"and cannot be modified."
            )
        now = datetime.now(UTC).replace(tzinfo=None)
        row.status = status.value
        if status == RunStatus.RUNNING and row.started_at is None:
            row.started_at = now
        if status in {RunStatus.COMPLETED, RunStatus.FAILED}:
            row.completed_at = now
        if error_message is not None:
            row.error_message = error_message
        if metrics_json is not None:
            row.metrics_json = json.dumps(metrics_json, ensure_ascii=False)
        if warnings_json is not None:
            row.warnings_json = json.dumps(warnings_json, ensure_ascii=False)
        if engine_name is not None:
            row.engine_name = engine_name
        if engine_model is not None:
            row.engine_model = engine_model
        if engine_device is not None:
            row.engine_device = engine_device
        if engine_language is not None:
            row.engine_language = engine_language

    def save_run_details(
        self,
        *,
        panels: list[StoredPanel],
        text_regions: list[StoredTextRegion],
        dialogue_candidates: list[StoredDialogueCandidate],
        text_associations: list[StoredTextAssociation],
    ) -> None:
        for panel in panels:
            self._session.add(panel_to_orm(panel))
        self._session.flush()
        for region in text_regions:
            self._session.add(text_region_to_orm(region))
        for dialogue in dialogue_candidates:
            self._session.add(dialogue_to_orm(dialogue))
        self._session.flush()
        for assoc in text_associations:
            self._session.add(association_to_orm(assoc))

    def list_by_image(self, source_image_id: UUID) -> list[ProcessingRun]:
        stmt = (
            select(ProcessingRunOrm)
            .where(ProcessingRunOrm.source_image_id == str(source_image_id))
            .order_by(ProcessingRunOrm.created_at.desc())
        )
        return [run_from_orm(row) for row in self._session.scalars(stmt).all()]

    def get_run_snapshot(self, run_id: UUID) -> dict[str, list[dict[str, object]]]:
        rid = str(run_id)
        panels = self._session.scalars(
            select(PanelOrm).where(PanelOrm.run_id == rid).order_by(PanelOrm.reading_order.asc())
        ).all()
        regions = self._session.scalars(
            select(TextRegionOrm)
            .where(TextRegionOrm.run_id == rid)
            .order_by(TextRegionOrm.reading_order.asc())
        ).all()
        dialogues = self._session.scalars(
            select(DialogueCandidateOrm)
            .where(DialogueCandidateOrm.run_id == rid)
            .order_by(DialogueCandidateOrm.local_id.asc())
        ).all()
        assocs = self._session.scalars(
            select(TextAssociationOrm)
            .where(TextAssociationOrm.run_id == rid)
            .order_by(TextAssociationOrm.reading_order.asc())
        ).all()
        return {
            "panels": [
                {
                    "id": p.id,
                    "local_id": p.local_id,
                    "reading_order": p.reading_order,
                    "bbox": {"x1": p.x1, "y1": p.y1, "x2": p.x2, "y2": p.y2},
                    "confidence": p.confidence,
                    "detection_method": p.detection_method,
                    "has_clear_border": bool(p.has_clear_border),
                    "requires_review": bool(p.requires_review),
                    "crop_relative_path": p.crop_relative_path,
                }
                for p in panels
            ],
            "text_regions": [
                {
                    "id": r.id,
                    "local_id": r.local_id,
                    "reading_order": r.reading_order,
                    "text": r.text,
                    "confidence": r.confidence,
                    "polygon": json.loads(r.polygon_json),
                    "type": r.region_type,
                    "speaker_id": r.speaker_id,
                    "requires_review": bool(r.requires_review),
                }
                for r in regions
            ],
            "dialogue_candidates": [
                {
                    "id": d.id,
                    "local_id": d.local_id,
                    "panel_id": d.panel_id,
                    "kind": d.kind,
                    "bbox": {"x1": d.x1, "y1": d.y1, "x2": d.x2, "y2": d.y2},
                    "confidence": d.confidence,
                    "detection_method": d.detection_method,
                    "requires_review": bool(d.requires_review),
                }
                for d in dialogues
            ],
            "text_associations": [
                {
                    "id": a.id,
                    "text_region_id": a.text_region_id,
                    "panel_id": a.panel_id,
                    "dialogue_candidate_id": a.dialogue_candidate_id,
                    "status": a.status,
                    "reading_order": a.reading_order,
                    "overlap_ratio": a.overlap_ratio,
                    "global_bbox": {
                        "x1": a.global_x1,
                        "y1": a.global_y1,
                        "x2": a.global_x2,
                        "y2": a.global_y2,
                    },
                    "requires_review": bool(a.requires_review),
                }
                for a in assocs
            ],
        }


class SqlAlchemyArtifactRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def add(self, artifact: Artifact) -> None:
        self._session.add(artifact_to_orm(artifact))

    def add_many(self, artifacts: list[Artifact]) -> None:
        for artifact in artifacts:
            self._session.add(artifact_to_orm(artifact))

    def get_by_id(self, artifact_id: UUID) -> Artifact | None:
        row = self._session.get(ArtifactOrm, str(artifact_id))
        return artifact_from_orm(row) if row is not None else None

    def list_by_run(self, run_id: UUID) -> list[Artifact]:
        stmt = (
            select(ArtifactOrm)
            .where(ArtifactOrm.run_id == str(run_id))
            .order_by(ArtifactOrm.relative_path.asc())
        )
        return [artifact_from_orm(row) for row in self._session.scalars(stmt).all()]
