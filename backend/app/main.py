"""Application factory. Only wires settings, logging, middleware, handlers and routers."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.openapi.utils import get_openapi

from app.activities.router import router as activities_router
from app.auth.router import me_router
from app.auth.router import router as auth_router
from app.care import jobs as care_jobs
from app.care.router import router as care_router
from app.chat.router import router as chat_router
from app.core.config import Settings, get_settings
from app.core.errors import register_exception_handlers
from app.core.logging import REQUEST_ID_HEADER, RequestIdMiddleware, configure_logging
from app.diaries.router import public_router as diary_public_router
from app.diaries.router import router as diary_router
from app.health.router import router as health_router
from app.notifications.router import router as notifications_router
from app.pets.router import router as pets_router
from app.photos.router import files_router, public_router, share_router
from app.photos.router import router as photos_router
from app.schedules.router import router as schedules_router
from app.voice.router import router as voice_router


def _mark_binary_files(node: Any) -> None:
    """Add ``format: binary`` to file fields so Swagger UI shows a file picker.

    FastAPI emits ``contentMediaType`` only (OpenAPI 3.1); the bundled Swagger UI
    then renders file fields as plain text boxes.
    """
    if isinstance(node, dict):
        if (
            node.get("type") == "string"
            and node.get("contentMediaType") == "application/octet-stream"
        ):
            node["format"] = "binary"
        for value in node.values():
            _mark_binary_files(value)
    elif isinstance(node, list):
        for value in node:
            _mark_binary_files(value)


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(settings.log_level, settings.log_json)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        stop = care_jobs.start(settings.cleanup_interval_seconds)
        try:
            yield
        finally:
            stop()

    app = FastAPI(
        lifespan=lifespan,
        title=settings.app_name,
        version="0.1.0",
        docs_url=None if settings.is_prod else "/docs",
        redoc_url=None,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=[REQUEST_ID_HEADER],
    )
    # Added last so it is the outermost middleware: every response gets a request ID.
    app.add_middleware(RequestIdMiddleware)

    register_exception_handlers(app)

    def custom_openapi() -> dict[str, Any]:
        if app.openapi_schema is None:
            schema = get_openapi(
                title=app.title,
                version=app.version,
                routes=app.routes,
                description=app.description,
            )
            _mark_binary_files(schema)
            app.openapi_schema = schema
        return app.openapi_schema

    app.openapi = custom_openapi  # type: ignore[method-assign]

    app.include_router(health_router)
    app.include_router(auth_router)
    app.include_router(me_router)
    app.include_router(pets_router)
    app.include_router(notifications_router)
    app.include_router(chat_router)
    app.include_router(activities_router)
    app.include_router(photos_router)
    app.include_router(care_router)
    app.include_router(schedules_router)
    app.include_router(voice_router)
    app.include_router(diary_router)
    app.include_router(diary_public_router)
    app.include_router(share_router)
    app.include_router(public_router)
    app.include_router(files_router)
    return app


app = create_app()
