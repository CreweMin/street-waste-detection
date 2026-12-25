"""FastAPI application factory, lifespan init, and uniform error handlers."""

from contextlib import asynccontextmanager
from typing import AsyncIterator, Optional

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.api import detections, health, jobs, media, tasks, videos
from app.config import Settings, get_settings
from app.db.init_db import init_db
from app.db.session import create_db_engine, create_session_factory
from app.services.jobs import recover_interrupted_jobs
from app.errors import (
    INTERNAL_ERROR,
    INVALID_FILE_TYPE,
    INVALID_PATH,
    RESOURCE_NOT_FOUND,
    AppError,
    build_error_payload,
)
from app.storage.local import LocalMediaStorage


def create_app(settings: Optional[Settings] = None) -> FastAPI:
    """Create and configure the FastAPI application instance."""
    resolved_settings = settings or get_settings()
    engine = create_db_engine(resolved_settings.database_url)
    session_factory = create_session_factory(engine)
    storage = LocalMediaStorage(resolved_settings.data_media_root)

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        init_db(engine)
        storage.ensure_directories()
        db = session_factory()
        try:
            recovered_count = recover_interrupted_jobs(db)
            app.state.recovered_jobs_on_startup = recovered_count
        finally:
            db.close()
        yield
        engine.dispose()

    app = FastAPI(
        title="Street Waste Detection API (MVP)",
        version="1.0.0",
        lifespan=lifespan,
    )

    app.state.settings = resolved_settings
    app.state.engine = engine
    app.state.session_factory = session_factory
    app.state.storage = storage

    app.add_middleware(
        CORSMiddleware,
        allow_origins=resolved_settings.cors_allowed_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.exception_handler(AppError)
    async def _handle_app_error(_request: Request, exc: AppError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content=build_error_payload(
                code=exc.code,
                message=exc.message,
                details=exc.details,
            ),
        )

    @app.exception_handler(RequestValidationError)
    async def _handle_validation_error(
        _request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        return JSONResponse(
            status_code=422,
            content=build_error_payload(
                code=INVALID_FILE_TYPE,
                message="Request validation failed.",
                details={"errors": exc.errors()},
            ),
        )

    @app.exception_handler(StarletteHTTPException)
    async def _handle_http_error(
        _request: Request, exc: StarletteHTTPException
    ) -> JSONResponse:
        if exc.status_code == 404:
            code = RESOURCE_NOT_FOUND
        elif exc.status_code == 400:
            code = INVALID_PATH
        else:
            code = INTERNAL_ERROR
        return JSONResponse(
            status_code=exc.status_code,
            content=build_error_payload(
                code=code,
                message=str(exc.detail) if exc.detail else "HTTP error.",
            ),
        )

    @app.exception_handler(Exception)
    async def _handle_unexpected_error(
        _request: Request, _exc: Exception
    ) -> JSONResponse:
        return JSONResponse(
            status_code=500,
            content=build_error_payload(
                code=INTERNAL_ERROR,
                message="An unexpected internal server error occurred.",
            ),
        )

    app.include_router(health.router, prefix="/api")
    app.include_router(videos.router, prefix="/api")
    app.include_router(jobs.router, prefix="/api")
    app.include_router(detections.router, prefix="/api")
    app.include_router(tasks.router, prefix="/api")
    app.include_router(media.router, prefix="/api")

    return app


app = create_app()
