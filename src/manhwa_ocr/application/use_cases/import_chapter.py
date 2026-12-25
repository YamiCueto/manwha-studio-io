from __future__ import annotations

import hashlib
import shutil
import tempfile
from pathlib import Path
from uuid import uuid4

from manhwa_ocr.domain.models import (
    ChapterImportResult,
    ChapterPage,
    ImportChapterRequest,
    ImportSourceKind,
    InvalidImageError,
    PersistenceError,
    SourceImage,
    natural_sort_key,
)
from manhwa_ocr.domain.ports import ImageReader, ZipArchiveExtractor

_ALLOWED_EXTENSIONS: frozenset[str] = frozenset({".png", ".jpg", ".jpeg", ".webp"})
_FORMAT_TO_EXT: dict[str, str] = {"PNG": ".png", "JPEG": ".jpg", "WEBP": ".webp"}


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(65536):
            digest.update(chunk)
    return digest.hexdigest()


class ImportChapterUseCase:
    def __init__(
        self,
        *,
        uow_factory,
        image_reader: ImageReader,
        zip_extractor: ZipArchiveExtractor,
    ) -> None:
        self._uow_factory = uow_factory
        self._image_reader = image_reader
        self._zip_extractor = zip_extractor

    def execute(self, request: ImportChapterRequest) -> ChapterImportResult:
        with self._uow_factory() as uow:
            project = uow.projects.get_by_id(request.project_id)
            if project is None:
                raise PersistenceError(f"Project not found: {request.project_id}")
            chapter = uow.chapters.get_by_id(request.chapter_id)
            if chapter is None:
                raise PersistenceError(f"Chapter not found: {request.chapter_id}")
            if chapter.project_id != request.project_id:
                raise PersistenceError(
                    f"Chapter '{request.chapter_id}' does not belong to "
                    f"project '{request.project_id}'."
                )

        storage_root = request.storage_root.expanduser().resolve()
        if request.zip_path is not None:
            with tempfile.TemporaryDirectory(prefix="manhwa_zip_") as tmp_dir:
                extracted = self._zip_extractor.extract_images(
                    request.zip_path, Path(tmp_dir), request.zip_limits
                )
                return self._import_paths(
                    request=request,
                    storage_root=storage_root,
                    source_kind=ImportSourceKind.ZIP,
                    paths=extracted,
                )

        if request.directory is not None:
            if not request.directory.exists() or not request.directory.is_dir():
                raise InvalidImageError(f"Import directory does not exist: {request.directory}")
            paths = sorted(
                (
                    p
                    for p in request.directory.iterdir()
                    if p.is_file() and p.suffix.lower() in _ALLOWED_EXTENSIONS
                ),
                key=lambda p: natural_sort_key(p.name),
            )
            return self._import_paths(
                request=request,
                storage_root=storage_root,
                source_kind=ImportSourceKind.DIRECTORY,
                paths=paths,
            )

        paths = sorted(request.files, key=lambda p: natural_sort_key(p.name))
        return self._import_paths(
            request=request,
            storage_root=storage_root,
            source_kind=ImportSourceKind.FILES,
            paths=paths,
        )

    def _import_paths(
        self,
        *,
        request: ImportChapterRequest,
        storage_root: Path,
        source_kind: ImportSourceKind,
        paths: list[Path],
    ) -> ChapterImportResult:
        if not paths:
            raise InvalidImageError("No supported PNG, JPEG, or WebP images found to import.")

        validated: list[tuple[Path, str, str, int, int]] = []
        for path in paths:
            loaded = self._image_reader.read(path)
            sha256 = _sha256_file(path)
            validated.append((path, sha256, loaded.image_format, loaded.width, loaded.height))

        created_copies: list[Path] = []
        with self._uow_factory() as uow:
            existing_pages = uow.chapter_pages.list_by_chapter(request.chapter_id)
            existing_by_key = {(p.source_image_id, p.original_filename): p for p in existing_pages}
            seen_image_ids = {p.source_image_id for p in existing_pages}
            next_page_number = max((p.page_number for p in existing_pages), default=0) + 1

            new_pages: list[ChapterPage] = []
            skipped = 0
            duplicates = 0

            try:
                for path, sha256, img_format, width, height in validated:
                    source_image = uow.source_images.find_by_chapter_and_sha256(
                        request.chapter_id, sha256
                    )
                    if source_image is None:
                        image_id = uuid4()
                        ext = _FORMAT_TO_EXT.get(img_format, path.suffix.lower())
                        dest = (
                            storage_root
                            / "projects"
                            / str(request.project_id)
                            / "chapters"
                            / str(request.chapter_id)
                            / "images"
                            / str(image_id)
                            / f"original{ext}"
                        )
                        dest.parent.mkdir(parents=True, exist_ok=True)
                        tmp_dest = dest.with_suffix(f"{dest.suffix}.tmp")
                        shutil.copy2(path, tmp_dest)
                        tmp_dest.replace(dest)
                        created_copies.append(dest)
                        rel_path = dest.resolve().relative_to(storage_root).as_posix()
                        source_image = SourceImage(
                            id=image_id,
                            chapter_id=request.chapter_id,
                            filename=path.name,
                            relative_path=rel_path,
                            sha256=sha256,
                            image_format=img_format,
                            width=width,
                            height=height,
                        )
                        uow.source_images.add(source_image)
                        uow.flush()

                    if (source_image.id, path.name) in existing_by_key:
                        skipped += 1
                        continue

                    is_dup = source_image.id in seen_image_ids
                    if is_dup:
                        duplicates += 1
                    seen_image_ids.add(source_image.id)

                    new_pages.append(
                        ChapterPage(
                            id=uuid4(),
                            chapter_id=request.chapter_id,
                            source_image_id=source_image.id,
                            page_number=next_page_number,
                            original_filename=path.name,
                            source_kind=source_kind,
                            is_duplicate=is_dup,
                        )
                    )
                    next_page_number += 1

                if new_pages:
                    uow.chapter_pages.add_many(new_pages)
                uow.commit()
            except Exception:
                uow.rollback()
                for copied in created_copies:
                    copied.unlink(missing_ok=True)
                raise

            all_pages = uow.chapter_pages.list_by_chapter(request.chapter_id)

        return ChapterImportResult(
            chapter_id=request.chapter_id,
            source_kind=source_kind,
            pages_total=len(all_pages),
            pages_imported=len(new_pages),
            pages_skipped_existing=skipped,
            duplicates_detected=duplicates,
            pages=all_pages,
        )
