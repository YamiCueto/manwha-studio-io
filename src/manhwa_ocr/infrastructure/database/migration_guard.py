from __future__ import annotations

from manhwa_ocr.infrastructure.database.settings import ALLOWED_TEST_DB_NAME


def assert_destructive_migration_allowed(active_database: str | None) -> None:
    if active_database != ALLOWED_TEST_DB_NAME:
        raise RuntimeError(
            "Destructive migration blocked (fail-closed): "
            f"active database is {active_database!r}, expected {ALLOWED_TEST_DB_NAME!r}."
        )
