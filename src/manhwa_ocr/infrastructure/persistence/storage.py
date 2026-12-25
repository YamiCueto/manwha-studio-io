from __future__ import annotations

from pathlib import Path, PurePosixPath

from manhwa_ocr.domain.models import PersistenceError


def resolve_storage_root(raw_root: Path | str) -> Path:
    return Path(raw_root).expanduser().resolve()


def to_storage_relative_path(storage_root: Path, artifact_path: Path) -> str:
    root_resolved = storage_root.expanduser().resolve()
    target_resolved = artifact_path.expanduser().resolve()
    try:
        rel = target_resolved.relative_to(root_resolved)
    except ValueError as exc:
        raise PersistenceError(
            f"Artifact path '{target_resolved}' escapes STORAGE_ROOT '{root_resolved}'."
        ) from exc
    return rel.as_posix()


def resolve_artifact_path(storage_root: Path, relative_path: str) -> Path:
    posix = PurePosixPath(relative_path)
    if posix.is_absolute() or ".." in posix.parts:
        raise PersistenceError(
            f"Invalid artifact relative path '{relative_path}': "
            "traversal or absolute path forbidden."
        )
    if Path(relative_path).is_absolute():
        raise PersistenceError(
            f"Invalid artifact relative path '{relative_path}': absolute path forbidden."
        )
    root_resolved = storage_root.expanduser().resolve()
    candidate = (root_resolved / Path(*posix.parts)).resolve()
    try:
        candidate.relative_to(root_resolved)
    except ValueError as exc:
        raise PersistenceError(
            f"Resolved artifact path '{candidate}' escapes STORAGE_ROOT '{root_resolved}'."
        ) from exc
    return candidate
