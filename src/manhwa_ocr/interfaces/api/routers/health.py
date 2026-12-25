from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy import text

from manhwa_ocr.interfaces.api.deps import ApiContainer, get_container
from manhwa_ocr.interfaces.api.schemas import HealthResponse

router = APIRouter(prefix="/health", tags=["health"])


@router.get("", response_model=HealthResponse)
def get_health(container: ApiContainer = Depends(get_container)) -> HealthResponse:
    db_ok = False
    revision: str | None = None
    try:
        with container.engine.connect() as conn:
            revision = conn.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
            db_ok = True
    except Exception:
        db_ok = False
    return HealthResponse(
        status="ok" if db_ok else "degraded",
        database_connected=db_ok,
        alembic_revision=revision,
        storage_root_configured=container.storage_root.exists(),
        ocr_device="cpu",
        offline_ready=True,
    )
