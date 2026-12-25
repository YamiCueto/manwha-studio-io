from __future__ import annotations

import json
from datetime import UTC, datetime
from uuid import UUID

from manhwa_ocr.domain.models.persistence import (
    Artifact,
    Chapter,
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


def _to_naive_utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value
    return value.astimezone(UTC).replace(tzinfo=None)


def _from_naive_utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def project_to_orm(model: Project) -> ProjectOrm:
    return ProjectOrm(
        id=str(model.id),
        name=model.name,
        slug=model.slug,
        description=model.description,
        created_at=_to_naive_utc(model.created_at),
        updated_at=_to_naive_utc(model.updated_at),
    )


def project_from_orm(row: ProjectOrm) -> Project:
    return Project(
        id=UUID(row.id),
        name=row.name,
        slug=row.slug,
        description=row.description,
        created_at=_from_naive_utc(row.created_at),
        updated_at=_from_naive_utc(row.updated_at),
    )


def chapter_to_orm(model: Chapter) -> ChapterOrm:
    return ChapterOrm(
        id=str(model.id),
        project_id=str(model.project_id),
        chapter_number=model.chapter_number,
        title=model.title,
        created_at=_to_naive_utc(model.created_at),
        updated_at=_to_naive_utc(model.updated_at),
    )


def chapter_from_orm(row: ChapterOrm) -> Chapter:
    return Chapter(
        id=UUID(row.id),
        project_id=UUID(row.project_id),
        chapter_number=row.chapter_number,
        title=row.title,
        created_at=_from_naive_utc(row.created_at),
        updated_at=_from_naive_utc(row.updated_at),
    )


def source_image_to_orm(model: SourceImage) -> SourceImageOrm:
    return SourceImageOrm(
        id=str(model.id),
        chapter_id=str(model.chapter_id),
        filename=model.filename,
        relative_path=model.relative_path,
        sha256=model.sha256,
        image_format=model.image_format,
        width=model.width,
        height=model.height,
        created_at=_to_naive_utc(model.created_at),
    )


def source_image_from_orm(row: SourceImageOrm) -> SourceImage:
    return SourceImage(
        id=UUID(row.id),
        chapter_id=UUID(row.chapter_id),
        filename=row.filename,
        relative_path=row.relative_path,
        sha256=row.sha256,
        image_format=row.image_format,
        width=row.width,
        height=row.height,
        created_at=_from_naive_utc(row.created_at),
    )


def run_to_orm(model: ProcessingRun) -> ProcessingRunOrm:
    return ProcessingRunOrm(
        id=str(model.id),
        source_image_id=str(model.source_image_id),
        run_kind=model.run_kind.value,
        status=model.status.value,
        schema_version=model.schema_version,
        engine_name=model.engine_name,
        engine_model=model.engine_model,
        engine_device=model.engine_device,
        engine_language=model.engine_language,
        config_json=json.dumps(model.config_json, ensure_ascii=False),
        warnings_json=json.dumps(model.warnings_json, ensure_ascii=False),
        metrics_json=json.dumps(model.metrics_json, ensure_ascii=False),
        error_message=model.error_message,
        started_at=_to_naive_utc(model.started_at),
        completed_at=_to_naive_utc(model.completed_at),
        created_at=_to_naive_utc(model.created_at),
    )


def run_from_orm(row: ProcessingRunOrm) -> ProcessingRun:
    return ProcessingRun(
        id=UUID(row.id),
        source_image_id=UUID(row.source_image_id),
        run_kind=RunKind(row.run_kind),
        status=RunStatus(row.status),
        schema_version=row.schema_version,
        engine_name=row.engine_name,
        engine_model=row.engine_model,
        engine_device=row.engine_device,
        engine_language=row.engine_language,
        config_json=json.loads(row.config_json),
        warnings_json=json.loads(row.warnings_json),
        metrics_json=json.loads(row.metrics_json),
        error_message=row.error_message,
        started_at=_from_naive_utc(row.started_at),
        completed_at=_from_naive_utc(row.completed_at),
        created_at=_from_naive_utc(row.created_at),
    )


def panel_to_orm(model: StoredPanel) -> PanelOrm:
    return PanelOrm(
        id=str(model.id),
        run_id=str(model.run_id),
        local_id=model.local_id,
        reading_order=model.reading_order,
        x1=model.x1,
        y1=model.y1,
        x2=model.x2,
        y2=model.y2,
        confidence=model.confidence,
        detection_method=model.detection_method,
        has_clear_border=model.has_clear_border,
        requires_review=model.requires_review,
        crop_relative_path=model.crop_relative_path,
    )


def text_region_to_orm(model: StoredTextRegion) -> TextRegionOrm:
    return TextRegionOrm(
        id=str(model.id),
        run_id=str(model.run_id),
        local_id=model.local_id,
        reading_order=model.reading_order,
        text=model.text,
        confidence=model.confidence,
        polygon_json=json.dumps(model.polygon_json, ensure_ascii=False),
        region_type=model.region_type,
        speaker_id=model.speaker_id,
        requires_review=model.requires_review,
    )


def dialogue_to_orm(model: StoredDialogueCandidate) -> DialogueCandidateOrm:
    return DialogueCandidateOrm(
        id=str(model.id),
        run_id=str(model.run_id),
        panel_id=str(model.panel_id) if model.panel_id is not None else None,
        local_id=model.local_id,
        kind=model.kind,
        x1=model.x1,
        y1=model.y1,
        x2=model.x2,
        y2=model.y2,
        local_x1=model.local_x1,
        local_y1=model.local_y1,
        local_x2=model.local_x2,
        local_y2=model.local_y2,
        confidence=model.confidence,
        detection_method=model.detection_method,
        requires_review=model.requires_review,
    )


def association_to_orm(model: StoredTextAssociation) -> TextAssociationOrm:
    return TextAssociationOrm(
        id=str(model.id),
        run_id=str(model.run_id),
        text_region_id=str(model.text_region_id),
        panel_id=str(model.panel_id) if model.panel_id is not None else None,
        dialogue_candidate_id=(
            str(model.dialogue_candidate_id) if model.dialogue_candidate_id is not None else None
        ),
        status=model.status,
        reading_order=model.reading_order,
        overlap_ratio=model.overlap_ratio,
        global_x1=model.global_x1,
        global_y1=model.global_y1,
        global_x2=model.global_x2,
        global_y2=model.global_y2,
        local_x1=model.local_x1,
        local_y1=model.local_y1,
        local_x2=model.local_x2,
        local_y2=model.local_y2,
        local_polygon_json=(
            json.dumps(model.local_polygon_json, ensure_ascii=False)
            if model.local_polygon_json is not None
            else None
        ),
        candidate_panel_local_ids_json=json.dumps(
            model.candidate_panel_local_ids_json, ensure_ascii=False
        ),
        requires_review=model.requires_review,
    )


def artifact_to_orm(model: Artifact) -> ArtifactOrm:
    return ArtifactOrm(
        id=str(model.id),
        run_id=str(model.run_id),
        artifact_type=model.artifact_type,
        relative_path=model.relative_path,
        sha256=model.sha256,
        size_bytes=model.size_bytes,
        mime_type=model.mime_type,
        created_at=_to_naive_utc(model.created_at),
    )


def artifact_from_orm(row: ArtifactOrm) -> Artifact:
    return Artifact(
        id=UUID(row.id),
        run_id=UUID(row.run_id),
        artifact_type=row.artifact_type,
        relative_path=row.relative_path,
        sha256=row.sha256,
        size_bytes=row.size_bytes,
        mime_type=row.mime_type,
        created_at=_from_naive_utc(row.created_at),
    )
