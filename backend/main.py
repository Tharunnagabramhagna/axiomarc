"""FastAPI application factory and router wiring for AxiomArc."""

from http.cookies import SimpleCookie
import json
import logging
from pathlib import Path
import re
import time
from urllib.parse import urlsplit
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from backend.core.config import Settings, get_settings
from backend.core.errors import register_exception_handlers
from backend.core.logging import configure_logging, request_id_ctx
from backend.dependencies import get_session_factory
from backend.routers import attempts, auth, chat, classes, education, health, history, insights, learning_dna, premium, tutor

_MAX_EXTRACT_CONTENT_LENGTH = 11 * 1024 * 1024  # 10 MB image + multipart overhead
_UNSAFE_HTTP_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})
_FORM_SIMPLE_TYPES = ("application/x-www-form-urlencoded", "text/plain")


class _PayloadTooLargeError(Exception):
    """Internal signal raised when streamed ASGI request bytes exceed upload cap."""


def _normalize_origin(raw: str) -> str | None:
    """Parse canonical scheme://host[:port] origin; reject null, wildcards, paths, userinfo."""
    cleaned = raw.strip()
    if not cleaned or cleaned.lower() == "null" or cleaned == "*":
        return None
    try:
        parts = urlsplit(cleaned)
    except ValueError:
        return None
    if parts.scheme.lower() not in ("http", "https") or not parts.netloc:
        return None
    if "@" in parts.netloc or parts.query or parts.fragment:
        return None
    if parts.path and parts.path != "/":
        return None
    return f"{parts.scheme.lower()}://{parts.netloc.lower()}"


def _extract_referer_origin(raw: str) -> str | None:
    """Extract canonical scheme://host[:port] origin from a Referer URL."""
    cleaned = raw.strip()
    if not cleaned:
        return None
    try:
        parts = urlsplit(cleaned)
    except ValueError:
        return None
    if parts.scheme.lower() not in ("http", "https") or not parts.netloc or "@" in parts.netloc:
        return None
    return f"{parts.scheme.lower()}://{parts.netloc.lower()}"


def _headers_dict(scope: Scope) -> dict[str, str]:
    headers: dict[str, str] = {}
    for k, v in scope.get("headers", []):
        key = k.decode("latin-1").lower()
        val = v.decode("latin-1")
        if key not in headers:
            headers[key] = val
    return headers


def _has_cookie(cookie_header: str | None, name: str) -> bool:
    if not cookie_header:
        return False
    parsed: SimpleCookie = SimpleCookie()
    try:
        parsed.load(cookie_header)
    except Exception:
        return f"{name}=" in cookie_header
    return name in parsed


async def _send_json_error(
    send: Send,
    status_code: int,
    code: str,
    message: str,
) -> None:
    body = json.dumps(
        {"error": {"code": code, "message": message, "details": []}}
    ).encode("utf-8")
    await send(
        {
            "type": "http.response.start",
            "status": status_code,
            "headers": [
                (b"content-type", b"application/json"),
                (b"content-length", str(len(body)).encode("ascii")),
                (b"cache-control", b"no-store"),
            ],
        }
    )
    await send({"type": "http.response.body", "body": body})


class _CsrfOriginMiddleware:
    """Canonical Origin/Referer/Fetch-Metadata CSRF guard without trusting Host/X-Forwarded-Host."""

    def __init__(self, app: ASGIApp, *, settings: Settings) -> None:
        self.app = app
        self.settings = settings
        origins = {
            norm
            for origin in settings.cors_origins
            if (norm := _normalize_origin(origin)) is not None
        }
        if settings.app_env == "test":
            origins.add("http://testserver")
        self.allowed_origins = frozenset(origins)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if (
            scope["type"] != "http"
            or scope.get("method") not in _UNSAFE_HTTP_METHODS
            or not scope.get("path", "").startswith("/api")
        ):
            await self.app(scope, receive, send)
            return

        headers = _headers_dict(scope)
        sec_fetch_site = (headers.get("sec-fetch-site") or "").strip().lower()
        if sec_fetch_site == "cross-site":
            await _send_json_error(
                send, 403, "CSRF_ORIGIN_MISMATCH", "Cross-site state-changing request rejected."
            )
            return

        raw_origin = headers.get("origin")
        raw_referer = headers.get("referer")

        if raw_origin is not None:
            norm_origin = _normalize_origin(raw_origin)
            if norm_origin is None or norm_origin not in self.allowed_origins:
                await _send_json_error(
                    send,
                    403,
                    "CSRF_ORIGIN_MISMATCH",
                    "Cross-site state-changing request rejected.",
                )
                return
        elif raw_referer is not None:
            ref_origin = _extract_referer_origin(raw_referer)
            if ref_origin is None or ref_origin not in self.allowed_origins:
                await _send_json_error(
                    send,
                    403,
                    "CSRF_ORIGIN_MISMATCH",
                    "Cross-site state-changing request rejected.",
                )
                return
        else:
            content_type = (headers.get("content-type") or "").split(";", 1)[0].strip().lower()
            has_session = _has_cookie(headers.get("cookie"), self.settings.session_cookie_name)
            if (
                (sec_fetch_site and sec_fetch_site != "same-origin")
                or content_type in _FORM_SIMPLE_TYPES
                or (self.settings.app_env == "production" and has_session)
            ):
                await _send_json_error(
                    send,
                    403,
                    "CSRF_ORIGIN_MISMATCH",
                    "Missing origin verification for state-changing request.",
                )
                return

        await self.app(scope, receive, send)


class _StreamingUploadLimitMiddleware:
    """Enforce bounded request bytes on upload endpoints before multipart spooling."""

    def __init__(self, app: ASGIApp, *, max_bytes: int = _MAX_EXTRACT_CONTENT_LENGTH) -> None:
        self.app = app
        self.max_bytes = max_bytes

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        path = scope.get("path")
        method = scope.get("method")
        is_extract = method == "POST" and path == "/api/tutor/extract"
        is_avatar = method in ("POST", "PUT") and path == "/api/me/avatar"
        is_answer_sheet = method == "POST" and path == "/api/answer-sheets"
        if scope["type"] != "http" or not (is_extract or is_avatar or is_answer_sheet):
            await self.app(scope, receive, send)
            return

        effective_max = (26 * 1024 * 1024) if is_answer_sheet else self.max_bytes
        headers = _headers_dict(scope)
        raw_len = headers.get("content-length")
        if raw_len is not None:
            if not raw_len.isdigit() or int(raw_len) > effective_max:
                await _send_json_error(
                    send,
                    413,
                    "FILE_TOO_LARGE",
                    "Uploaded file exceeds the allowed size limit.",
                )
                return

        seen_bytes = 0
        response_started = False

        async def limited_receive() -> Message:
            nonlocal seen_bytes
            message = await receive()
            if message["type"] == "http.request":
                seen_bytes += len(message.get("body", b""))
                if seen_bytes > effective_max:
                    raise _PayloadTooLargeError()
            return message

        async def tracked_send(message: Message) -> None:
            nonlocal response_started
            if message["type"] == "http.response.start":
                response_started = True
            await send(message)

        try:
            await self.app(scope, limited_receive, tracked_send)
        except _PayloadTooLargeError:
            if not response_started:
                await _send_json_error(
                    send,
                    413,
                    "FILE_TOO_LARGE",
                    "Uploaded image exceeds the 10 MB limit.",
                )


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

    # Inner -> Outer order: _StreamingUploadLimitMiddleware -> _CsrfOriginMiddleware -> CORSMiddleware
    application.add_middleware(_StreamingUploadLimitMiddleware)
    application.add_middleware(_CsrfOriginMiddleware, settings=resolved_settings)
    application.add_middleware(
        CORSMiddleware,
        allow_origins=resolved_settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @application.middleware("http")
    async def log_requests(request: Request, call_next):
        raw_req_id = (request.headers.get("x-request-id") or "").strip()
        req_id = (
            raw_req_id
            if raw_req_id and re.fullmatch(r"[A-Za-z0-9\-_]{1,64}", raw_req_id)
            else uuid4().hex[:16]
        )
        token = request_id_ctx.set(req_id)
        start = time.perf_counter()
        try:
            response = await call_next(request)
            if request.url.path.startswith("/api"):
                response.headers.setdefault("Cache-Control", "no-store")
            response.headers["X-Request-Id"] = req_id
            duration_ms = round((time.perf_counter() - start) * 1000, 2)
            request_logger.info(
                "%s %s -> %s (%.2fms)",
                request.method,
                request.url.path,
                response.status_code,
                duration_ms,
            )
            return response
        finally:
            request_id_ctx.reset(token)

    register_exception_handlers(application)

    application.include_router(health.router, prefix="/api")
    application.include_router(auth.router, prefix="/api")
    application.include_router(classes.router, prefix="/api")
    application.include_router(tutor.router, prefix="/api")
    application.include_router(chat.router, prefix="/api")
    application.include_router(learning_dna.router, prefix="/api")
    application.include_router(education.router, prefix="/api")
    application.include_router(premium.router, prefix="/api")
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

        manifest_file = dist_dir / "manifest.webmanifest"
        if manifest_file.is_file():

            @application.get("/manifest.webmanifest", include_in_schema=False)
            def serve_manifest() -> FileResponse:
                return FileResponse(manifest_file, media_type="application/manifest+json")

        sw_file = dist_dir / "sw.js"
        if sw_file.is_file():

            @application.get("/sw.js", include_in_schema=False)
            def serve_service_worker() -> FileResponse:
                return FileResponse(
                    sw_file,
                    media_type="application/javascript",
                    headers={"Cache-Control": "no-cache"},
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
