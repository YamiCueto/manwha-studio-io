from __future__ import annotations

from types import TracebackType
from typing import Protocol
from uuid import UUID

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


class ProjectRepository(Protocol):
    def add(self, project: Project) -> None: ...

    def get_by_id(self, project_id: UUID) -> Project | None: ...

    def get_by_slug(self, slug: str) -> Project | None: ...

    def update(self, project: Project) -> None: ...

    def delete(self, project_id: UUID) -> bool: ...

    def list_all(self) -> list[Project]: ...


class ChapterRepository(Protocol):
    def add(self, chapter: Chapter) -> None: ...

    def get_by_id(self, chapter_id: UUID) -> Chapter | None: ...

    def list_by_project(self, project_id: UUID) -> list[Chapter]: ...


class SourceImageRepository(Protocol):
    def add(self, image: SourceImage) -> None: ...

    def get_by_id(self, image_id: UUID) -> SourceImage | None: ...

    def find_by_chapter_and_sha256(self, chapter_id: UUID, sha256: str) -> SourceImage | None: ...

    def update_relative_path(self, image_id: UUID, relative_path: str) -> None: ...

    def list_by_chapter(self, chapter_id: UUID) -> list[SourceImage]: ...


class ProcessingRunRepository(Protocol):
    def add(self, run: ProcessingRun) -> None: ...

    def get_by_id(self, run_id: UUID) -> ProcessingRun | None: ...

    def assert_run_active(self, run_id: UUID) -> ProcessingRun: ...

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
    ) -> None: ...

    def save_run_details(
        self,
        *,
        panels: list[StoredPanel],
        text_regions: list[StoredTextRegion],
        dialogue_candidates: list[StoredDialogueCandidate],
        text_associations: list[StoredTextAssociation],
    ) -> None: ...

    def list_by_image(self, source_image_id: UUID) -> list[ProcessingRun]: ...


class ArtifactRepository(Protocol):
    def add(self, artifact: Artifact) -> None: ...

    def add_many(self, artifacts: list[Artifact]) -> None: ...

    def get_by_id(self, artifact_id: UUID) -> Artifact | None: ...

    def list_by_run(self, run_id: UUID) -> list[Artifact]: ...


class UnitOfWork(Protocol):
    projects: ProjectRepository
    chapters: ChapterRepository
    source_images: SourceImageRepository
    runs: ProcessingRunRepository
    artifacts: ArtifactRepository
    chapter_pages: object
    batch_jobs: object
    reviews: object

    def __enter__(self) -> UnitOfWork: ...

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: TracebackType | None,
    ) -> None: ...

    def commit(self) -> None: ...

    def flush(self) -> None: ...

    def rollback(self) -> None: ...
