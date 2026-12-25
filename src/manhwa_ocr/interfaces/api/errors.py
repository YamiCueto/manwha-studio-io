from __future__ import annotations

from fastapi import FastAPI, HTTPException, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from manhwa_ocr.domain.models import (
    ConcurrencyConflictError,
    InvalidImageError,
    ManhwaOcrError,
    OcrInferenceError,
    PersistenceError,
    UnsupportedLanguageError,
)


def _error_response(
    status_code: int,
    code: str,
    message: str,
    details: dict[str, object] | None = None,
) -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        content={"error": {"code": code, "message": message, "details": details or {}}},
    )


def register_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(ConcurrencyConflictError)
    async def _handle_conflict(_req: Request, exc: ConcurrencyConflictError) -> JSONResponse:
        return _error_response(status.HTTP_409_CONFLICT, "conflict", str(exc))

    @app.exception_handler(InvalidImageError)
    async def _handle_invalid_image(_req: Request, exc: InvalidImageError) -> JSONResponse:
        return _error_response(status.HTTP_400_BAD_REQUEST, "invalid_input", str(exc))

    @app.exception_handler(UnsupportedLanguageError)
    async def _handle_language(_req: Request, exc: UnsupportedLanguageError) -> JSONResponse:
        return _error_response(status.HTTP_400_BAD_REQUEST, "unsupported_language", str(exc))

    @app.exception_handler(OcrInferenceError)
    async def _handle_ocr(_req: Request, exc: OcrInferenceError) -> JSONResponse:
        return _error_response(status.HTTP_500_INTERNAL_SERVER_ERROR, "ocr_error", str(exc))

    @app.exception_handler(PersistenceError)
    async def _handle_persistence(_req: Request, exc: PersistenceError) -> JSONResponse:
        text = str(exc)
        lowered = text.lower()
        if "not found" in lowered:
            return _error_response(status.HTTP_404_NOT_FOUND, "not_found", text)
        if any(
            token in lowered
            for token in ("actively owned", "already exists", "could not be claimed", "stale owner")
        ):
            return _error_response(status.HTTP_409_CONFLICT, "conflict", text)
        return _error_response(status.HTTP_400_BAD_REQUEST, "persistence_error", text)

    @app.exception_handler(LookupError)
    async def _handle_lookup(_req: Request, exc: LookupError) -> JSONResponse:
        return _error_response(status.HTTP_404_NOT_FOUND, "not_found", str(exc))

    @app.exception_handler(ValueError)
    async def _handle_value_error(_req: Request, exc: ValueError) -> JSONResponse:
        return _error_response(status.HTTP_400_BAD_REQUEST, "bad_request", str(exc))

    @app.exception_handler(ManhwaOcrError)
    async def _handle_domain(_req: Request, exc: ManhwaOcrError) -> JSONResponse:
        return _error_response(status.HTTP_400_BAD_REQUEST, "domain_error", str(exc))

    @app.exception_handler(RequestValidationError)
    async def _handle_validation(_req: Request, exc: RequestValidationError) -> JSONResponse:
        return _error_response(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            "validation_error",
            "Request validation failed.",
            {"errors": exc.errors()},
        )

    @app.exception_handler(HTTPException)
    async def _handle_http(_req: Request, exc: HTTPException) -> JSONResponse:
        return _error_response(exc.status_code, "http_error", str(exc.detail))
