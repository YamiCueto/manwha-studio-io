from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.engine import Engine

from manhwa_ocr.infrastructure.database import (
    DatabaseSettings,
    SqlAlchemyUnitOfWork,
    StorageSettings,
    create_database_engine,
    create_session_factory,
)
from manhwa_ocr.interfaces.api.deps import ALLOWED_LOCAL_ORIGINS, ApiContainer
from manhwa_ocr.interfaces.api.errors import register_exception_handlers
from manhwa_ocr.interfaces.api.routers import catalog, health, processing, reviews

_MUTATING_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})


def create_app(
    *,
    engine: Engine | None = None,
    storage_root: Path | None = None,
    allowed_origins: frozenset[str] = ALLOWED_LOCAL_ORIGINS,
) -> FastAPI:
    owns_engine = engine is None
    active_engine = engine or create_database_engine(DatabaseSettings())
    active_storage = (
        storage_root.expanduser().resolve()
        if storage_root is not None
        else StorageSettings().resolved_root()
    )
    session_factory = create_session_factory(active_engine)
    container = ApiContainer(
        engine=active_engine,
        uow_factory=lambda: SqlAlchemyUnitOfWork(session_factory),
        storage_root=active_storage,
        allowed_origins=allowed_origins,
    )

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        try:
            yield
        finally:
            if owns_engine:
                active_engine.dispose()

    app = FastAPI(
        title="Manhwa Studio IO Local API",
        version="0.3.0",
        docs_url="/api/docs",
        openapi_url="/api/v1/openapi.json",
        lifespan=lifespan,
    )
    app.state.container = container

    app.add_middleware(
        CORSMiddleware,
        allow_origins=sorted(allowed_origins),
        allow_credentials=False,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Content-Type", "Accept", "X-Requested-With"],
    )

    @app.middleware("http")
    async def _validate_mutating_origin(request: Request, call_next):
        if request.method in _MUTATING_METHODS:
            origin = request.headers.get("origin")
            if origin is not None and origin not in allowed_origins:
                return JSONResponse(
                    status_code=status.HTTP_403_FORBIDDEN,
                    content={
                        "error": {
                            "code": "forbidden_origin",
                            "message": f"Origin '{origin}' is not allowed for local mutations.",
                            "details": {},
                        }
                    },
                )
        return await call_next(request)

    register_exception_handlers(app)
    app.include_router(health.router, prefix="/api/v1")
    app.include_router(catalog.router, prefix="/api/v1")
    app.include_router(processing.router, prefix="/api/v1")
    app.include_router(reviews.router, prefix="/api/v1")
    return app
