from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from fastapi import Request
from sqlalchemy.engine import Engine

from manhwa_ocr.application.use_cases import (
    BatchProcessingUseCase,
    CatalogService,
    ExportChapterUseCase,
    ImportChapterUseCase,
)
from manhwa_ocr.domain.models import PersistenceError
from manhwa_ocr.infrastructure.database import SqlAlchemyUnitOfWork
from manhwa_ocr.infrastructure.imaging import PillowImageReader, SafeZipArchiveExtractor
from manhwa_ocr.infrastructure.persistence import resolve_artifact_path

ALLOWED_LOCAL_ORIGINS: frozenset[str] = frozenset(
    {
        "http://127.0.0.1:4200",
        "http://localhost:4200",
        "http://127.0.0.1:8000",
        "http://localhost:8000",
    }
)


@dataclass
class ApiContainer:
    engine: Engine
    uow_factory: Callable[[], SqlAlchemyUnitOfWork]
    storage_root: Path
    allowed_origins: frozenset[str] = ALLOWED_LOCAL_ORIGINS

    def catalog(self) -> CatalogService:
        return CatalogService(self.uow_factory, PillowImageReader())

    def importer(self) -> ImportChapterUseCase:
        return ImportChapterUseCase(
            uow_factory=self.uow_factory,
            image_reader=PillowImageReader(),
            zip_extractor=SafeZipArchiveExtractor(),
        )

    def batch_controller(self) -> BatchProcessingUseCase:
        def _unused_factory(*_args, **_kwargs):
            raise RuntimeError("OCR inference is executed only by the independent worker.")

        return BatchProcessingUseCase(
            uow_factory=self.uow_factory,
            storage_root=self.storage_root,
            artifact_path_resolver=resolve_artifact_path,
            ocr_engine_factory=_unused_factory,
            extract_use_case_factory=_unused_factory,
            segment_use_case_factory=_unused_factory,
        )

    def exporter(self) -> ExportChapterUseCase:
        return ExportChapterUseCase(uow_factory=self.uow_factory, storage_root=self.storage_root)

    def resolve_safe_storage_file(self, relative_path: str | None) -> Path:
        if not relative_path:
            raise PersistenceError("Stored file path is not available.")
        path = resolve_artifact_path(self.storage_root, relative_path)
        if not path.is_file():
            raise PersistenceError("Stored file not found inside STORAGE_ROOT.")
        return path


def get_container(request: Request) -> ApiContainer:
    return request.app.state.container
