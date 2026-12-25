from __future__ import annotations

from logging.config import fileConfig

from alembic import context
from sqlalchemy import engine_from_config, pool, text

from manhwa_ocr.infrastructure.database.migration_guard import (
    assert_destructive_migration_allowed,
)
from manhwa_ocr.infrastructure.database.orm import Base
from manhwa_ocr.infrastructure.database.settings import MigrationDatabaseSettings

config = context.config
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata


def _get_url() -> str:
    configured = config.get_main_option("sqlalchemy.url")
    if configured:
        return configured
    return MigrationDatabaseSettings().build_sqlalchemy_url()


def run_migrations_offline() -> None:
    url = config.get_main_option("sqlalchemy.url") or "mysql+pymysql://localhost/manhwa_studio"
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    section = config.get_section(config.config_ini_section, {})
    section["sqlalchemy.url"] = _get_url()
    connectable = engine_from_config(
        section,
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
        future=True,
    )
    with connectable.connect() as connection:

        def _guard_destructive(ctx, step, heads, run_args) -> None:
            if step.is_downgrade:
                active_db = connection.execute(text("SELECT DATABASE()")).scalar_one_or_none()
                assert_destructive_migration_allowed(active_db)

        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            compare_type=True,
            on_version_apply=_guard_destructive,
        )
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
