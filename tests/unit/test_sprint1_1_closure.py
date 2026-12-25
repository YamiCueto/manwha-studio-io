from __future__ import annotations

from pathlib import Path

import pytest

from manhwa_ocr.domain.models import PersistenceError
from manhwa_ocr.infrastructure.database import (
    ALLOWED_TEST_DB_NAME,
    StorageSettings,
    assert_destructive_migration_allowed,
)
from manhwa_ocr.infrastructure.persistence import (
    resolve_artifact_path,
    to_storage_relative_path,
)


def test_destructive_migration_guard_blocks_non_test_schemas() -> None:
    assert_destructive_migration_allowed(ALLOWED_TEST_DB_NAME)

    for bad_db in (None, "", "manhwa_studio", "other_project_db", "mysql", "MANHWA_STUDIO"):
        with pytest.raises(RuntimeError, match="fail-closed"):
            assert_destructive_migration_allowed(bad_db)


def test_storage_root_resolves_across_working_directories(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    storage_root = tmp_path / "stable_storage"
    artifact = storage_root / "projects" / "p1" / "chapters" / "c1" / "runs" / "r1" / "a.json"
    artifact.parent.mkdir(parents=True)
    artifact.write_text('{"ok": true}\n', encoding="utf-8")

    rel = to_storage_relative_path(storage_root, artifact)
    assert rel == "projects/p1/chapters/c1/runs/r1/a.json"

    other_cwd = tmp_path / "somewhere_else"
    other_cwd.mkdir()
    monkeypatch.chdir(other_cwd)
    monkeypatch.setenv("STORAGE_ROOT", str(storage_root))

    settings = StorageSettings(_env_file=None)
    recovered = resolve_artifact_path(settings.resolved_root(), rel)
    assert recovered == artifact.resolve()
    assert recovered.read_text(encoding="utf-8") == '{"ok": true}\n'


def test_storage_root_rejects_traversal_and_outside_paths(tmp_path: Path) -> None:
    root = tmp_path / "root"
    root.mkdir()
    outside = tmp_path / "secret.txt"
    outside.write_text("nope", encoding="utf-8")

    with pytest.raises(PersistenceError, match="escapes STORAGE_ROOT"):
        to_storage_relative_path(root, outside)

    with pytest.raises(PersistenceError, match="traversal or absolute"):
        resolve_artifact_path(root, "../secret.txt")

    with pytest.raises(PersistenceError, match="absolute path"):
        resolve_artifact_path(root, str(outside))
