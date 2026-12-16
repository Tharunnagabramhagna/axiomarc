"""FastAPI application factory and router wiring for AxiomArc."""

import logging
import time

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware

from backend.core.config import Settings, get_settings
from backend.core.errors import register_exception_handlers
from backend.core.logging import configure_logging
from backend.routers import attempts, health, history, insights, tutor


def create_app(settings: Settings | None = None) -> FastAPI:
    """Create and configure the AxiomArc FastAPI application."""
    resolved_settings = settings or get_settings()

    secret_values: tuple[str, ...] = ()
    if resolved_settings.gemini_api_key:
        secret_values = (resolved_settings.gemini_api_key.get_secret_value(),)

    configure_logging(
        level=resolved_settings.log_level,
        secret_values=secret_values,
    )
    request_logger = logging.getLogger("axiomarc.http")

    application = FastAPI(
        title=resolved_settings.app_name,
        version="0.1.0",
        docs_url="/api/docs" if resolved_settings.app_env != "production" else None,
        redoc_url="/api/redoc" if resolved_settings.app_env != "production" else None,
        openapi_url="/api/openapi.json" if resolved_settings.app_env != "production" else None,
    )

    application.add_middleware(
        CORSMiddleware,
        allow_origins=resolved_settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @application.middleware("http")
    async def log_requests(request: Request, call_next):
        start = time.perf_counter()
        response = await call_next(request)
        duration_ms = round((time.perf_counter() - start) * 1000, 2)
        request_logger.info(
            "%s %s -> %s (%.2fms)",
            request.method,
            request.url.path,
            response.status_code,
            duration_ms,
        )
        return response

    register_exception_handlers(application)

    application.include_router(health.router, prefix="/api")
    application.include_router(tutor.router, prefix="/api")
    application.include_router(attempts.router, prefix="/api")
    application.include_router(history.router, prefix="/api")
    application.include_router(insights.router, prefix="/api")

    return application


app = create_app()
