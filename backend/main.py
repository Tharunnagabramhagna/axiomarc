"""FastAPI application factory and router wiring for AxiomArc."""

import logging
from pathlib import Path
import time

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from backend.core.config import Settings, get_settings
from backend.core.errors import register_exception_handlers
from backend.core.logging import configure_logging
from backend.dependencies import get_session_factory
from backend.routers import attempts, auth, classes, health, history, insights, tutor

_MAX_EXTRACT_CONTENT_LENGTH = 11 * 1024 * 1024  # 10 MB image + multipart overhead
_UNSAFE_HTTP_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})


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
    application.state.settings = resolved_settings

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
        if (
            request.method == "POST"
            and request.url.path == "/api/tutor/extract"
        ):
            raw_len = request.headers.get("content-length")
            if raw_len and raw_len.isdigit() and int(raw_len) > _MAX_EXTRACT_CONTENT_LENGTH:
                return JSONResponse(
                    status_code=413,
                    content={
                        "error": {
                            "code": "FILE_TOO_LARGE",
                            "message": "Uploaded image exceeds the 10 MB limit.",
                            "details": [],
                        }
                    },
                )

        if (
            request.method in _UNSAFE_HTTP_METHODS
            and resolved_settings.session_cookie_name in request.cookies
        ):
            origin = request.headers.get("origin")
            if origin:
                normalized_origin = origin.rstrip("/")
                allowed_origins = {o.rstrip("/") for o in resolved_settings.cors_origins}
                allowed_origins.add(f"{request.url.scheme}://{request.url.netloc}".rstrip("/"))
                fwd_host = request.headers.get("x-forwarded-host")
                if fwd_host:
                    fwd_proto = request.headers.get("x-forwarded-proto") or request.url.scheme
                    allowed_origins.add(f"{fwd_proto}://{fwd_host.split(',')[0].strip()}".rstrip("/"))
                if normalized_origin not in allowed_origins:
                    return JSONResponse(
                        status_code=403,
                        content={
                            "error": {
                                "code": "CSRF_ORIGIN_MISMATCH",
                                "message": "Cross-site state-changing request rejected.",
                                "details": [],
                            }
                        },
                    )

        response = await call_next(request)
        if request.url.path.startswith("/api"):
            response.headers.setdefault("Cache-Control", "no-store")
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
    application.include_router(auth.router, prefix="/api")
    application.include_router(classes.router, prefix="/api")
    application.include_router(tutor.router, prefix="/api")
    application.include_router(attempts.router, prefix="/api")
    application.include_router(history.router, prefix="/api")
    application.include_router(insights.router, prefix="/api")

    # Initialize database schema for the configured database URL at app creation.
    get_session_factory(resolved_settings)

    dist_dir = Path(__file__).resolve().parent.parent / "frontend" / "dist"
    has_spa = (dist_dir / "index.html").is_file()
    if has_spa:
        assets_dir = dist_dir / "assets"
        if assets_dir.is_dir():
            application.mount(
                "/assets",
                StaticFiles(directory=str(assets_dir)),
                name="frontend-assets",
            )
        icons_dir = dist_dir / "icons"
        if icons_dir.is_dir():
            application.mount(
                "/icons",
                StaticFiles(directory=str(icons_dir)),
                name="frontend-icons",
            )

        @application.middleware("http")
        async def spa_fallback(request: Request, call_next):
            response = await call_next(request)
            if (
                response.status_code == 404
                and request.method in ("GET", "HEAD")
                and not request.url.path.startswith("/api")
            ):
                rel_path = request.url.path.lstrip("/")
                candidate = (dist_dir / rel_path).resolve()
                if (
                    rel_path
                    and str(candidate).startswith(str(dist_dir.resolve()))
                    and candidate.is_file()
                ):
                    return FileResponse(candidate)
                return FileResponse(dist_dir / "index.html")
            return response

    return application


app = create_app()
