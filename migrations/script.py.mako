"""${message}

Revision ID: ${up_revision}
Revises: ${down_revision | comma,n}
Create Date: ${create_date}
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import context, op

${imports if imports else ""}

revision: str = ${repr(up_revision)}
down_revision: str | Sequence[str] | None = ${repr(down_revision)}
branch_labels: str | Sequence[str] | None = ${repr(branch_labels)}
depends_on: str | Sequence[str] | None = ${repr(depends_on)}


def upgrade() -> None:
    ${upgrades if upgrades else "pass"}


def downgrade() -> None:
    if not context.is_offline_mode():
        from manhwa_ocr.infrastructure.database.migration_guard import (
            assert_destructive_migration_allowed,
        )

        active_db = op.get_bind().execute(sa.text("SELECT DATABASE()")).scalar_one_or_none()
        assert_destructive_migration_allowed(active_db)
    ${downgrades if downgrades else "pass"}
