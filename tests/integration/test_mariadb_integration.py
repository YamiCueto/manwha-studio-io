from __future__ import annotations

import os
from pathlib import Path
from uuid import uuid4

import pytest
from sqlalchemy import text

from manhwa_ocr.infrastructure.database import (
    ALLOWED_TEST_DB_NAME,
    DatabaseSettings,
    SqlAlchemyUnitOfWork,
    TestDatabaseSettings,
    create_database_engine,
    create_session_factory,
)


def _require_provisioned_test_db() -> TestDatabaseSettings:
    if not Path(".env.test").exists() and not os.environ.get("TEST_DB_PASSWORD"):
        pytest.skip("BLOCKED: manhwa_studio_test is not provisioned (.env.test missing).")
    settings = TestDatabaseSettings()
    assert settings.name == ALLOWED_TEST_DB_NAME
    return settings


@pytest.mark.mariadb
def test_mariadb_test_schema_connectivity_and_unicode_crud() -> None:
    settings = _require_provisioned_test_db()
    app_settings = DatabaseSettings(
        _env_file=None,
        DB_HOST=settings.host,
        DB_PORT=settings.port,
        DB_NAME=settings.name,
        DB_USER=settings.user,
        DB_PASSWORD=settings.password,
    )
    engine = create_database_engine(app_settings)
    factory = create_session_factory(engine)
    try:
        with engine.connect() as conn:
            active_db = conn.execute(text("SELECT DATABASE()")).scalar_one()
            assert active_db == ALLOWED_TEST_DB_NAME
        with SqlAlchemyUnitOfWork(factory) as uow:
            from manhwa_ocr.domain.models import Project

            slug = f"test-{uuid4().hex[:10]}"
            uow.projects.add(Project(id=uuid4(), name="한글 日本語 Español", slug=slug))
            uow.rollback()
    finally:
        engine.dispose()
