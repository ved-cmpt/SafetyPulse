"""SafetyPulse API and same-origin web gateway.

The production container serves the React SPA and the API from one origin:
* /api/v1/...   JSON API (OpenAPI docs at /api/v1/docs)
* /assets/...   hashed static assets
* anything else falls back to index.html for client-side routes
"""

from __future__ import annotations

import logging
import time
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy.exc import DBAPIError, IntegrityError
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.api.routes import cases, committees, documents, exports, programs, system, work
from app.core.config import get_settings
from app.core.errors import AppError
from app.core.logging import configure_logging, log_event, request_id_var
from app.jobs.background import JobThread

log = logging.getLogger("safetypulse.api")
API_PREFIX = "/api/v1"

CSP = (
    "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
    "font-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'; "
    "object-src 'none'"
)


def _error(
    status: int,
    code: str,
    message: str,
    request_id: str | None,
    field_errors: dict | None = None,
    details: dict | None = None,
) -> JSONResponse:
    body = {"code": code, "message": message, "field_errors": field_errors or {}, "request_id": request_id}
    if details:
        body["details"] = details
    return JSONResponse(status_code=status, content=body)


def _rid(request: Request) -> str | None:
    return getattr(request.state, "request_id", None) or request_id_var.get()


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    jobs = JobThread() if get_settings().run_jobs_in_web else None
    if jobs:
        jobs.start()
    try:
        yield
    finally:
        if jobs:
            jobs.stop()


def create_app() -> FastAPI:
    settings = get_settings()
    settings.validate_for_runtime()
    configure_logging(settings.log_level)
    app = FastAPI(
        title="SafetyPulse API",
        version="1.0.0",
        description=(
            "Corporate HSE governance demo API. All data is fictional. Workflow transitions are explicit commands "
            "with reasons and expected versions; there are no direct status updates. Errors use "
            "{code, message, field_errors, request_id}."
        ),
        openapi_url=f"{API_PREFIX}/openapi.json",
        docs_url=f"{API_PREFIX}/docs",
        redoc_url=None,
        lifespan=lifespan,
    )

    @app.middleware("http")
    async def request_context(request: Request, call_next):
        rid = request.headers.get("x-request-id")
        if not rid or len(rid) > 64 or not all(c.isalnum() or c in "-_" for c in rid):
            rid = uuid.uuid4().hex
        request.state.request_id = rid
        token = request_id_var.set(rid)
        start = time.perf_counter()
        try:
            response = await call_next(request)
        finally:
            request_id_var.reset(token)
        elapsed = round((time.perf_counter() - start) * 1000, 1)
        response.headers["X-Request-ID"] = rid
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=(), payment=()"
        response.headers["Cross-Origin-Opener-Policy"] = "same-origin"
        if not request.url.path.startswith(f"{API_PREFIX}/docs"):
            response.headers["Content-Security-Policy"] = CSP
        if settings.is_production:
            response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
        if request.url.path.startswith(API_PREFIX):
            response.headers.setdefault("Cache-Control", "no-store")
            token = request_id_var.set(rid)
            log_event(
                log,
                "request",
                method=request.method,
                path=request.url.path,
                status=response.status_code,
                duration_ms=elapsed,
            )
            request_id_var.reset(token)
        return response

    @app.exception_handler(AppError)
    async def app_error(request: Request, exc: AppError):
        return _error(exc.status_code, exc.code, exc.message, _rid(request), exc.field_errors, exc.details)

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, exc: RequestValidationError):
        fields: dict[str, str] = {}
        for err in exc.errors():
            loc = [str(p) for p in err.get("loc", []) if p not in ("body", "query", "path")]
            fields[".".join(loc) or "request"] = err.get("msg", "Invalid value")
        return _error(422, "validation_error", "Some fields are invalid.", _rid(request), fields)

    @app.exception_handler(StarletteHTTPException)
    async def http_error(request: Request, exc: StarletteHTTPException):
        code = {401: "unauthorized", 403: "forbidden", 404: "not_found", 405: "method_not_allowed"}.get(
            exc.status_code, "error"
        )
        return _error(exc.status_code, code, str(exc.detail), _rid(request))

    @app.exception_handler(IntegrityError)
    async def integrity_error(request: Request, exc: IntegrityError):
        log_event(log, "integrity error", logging.WARNING, error=str(exc.orig)[:300])
        return _error(
            409,
            "conflict",
            "The change conflicts with the current state of the record. Reload and retry.",
            _rid(request),
        )

    @app.exception_handler(DBAPIError)
    async def db_error(request: Request, exc: DBAPIError):
        log.exception("database error")
        return _error(
            503 if exc.connection_invalidated else 500,
            "server_error",
            "A server error occurred. Please retry.",
            _rid(request),
        )

    @app.exception_handler(Exception)
    async def unhandled(request: Request, exc: Exception):
        token = request_id_var.set(_rid(request))
        log.exception("unhandled error")
        request_id_var.reset(token)
        resp = _error(500, "server_error", "An unexpected error occurred.", _rid(request))
        resp.headers["X-Request-ID"] = _rid(request) or ""
        return resp

    for module in (system, programs, documents, committees, work, cases, exports):
        app.include_router(module.router, prefix=API_PREFIX)

    static_dir = Path(settings.static_dir) if settings.static_dir else None
    if static_dir and (static_dir / "index.html").exists():
        assets = static_dir / "assets"
        if assets.exists():
            app.mount("/assets", StaticFiles(directory=assets), name="assets")
        index = static_dir / "index.html"

        @app.get("/{full_path:path}", include_in_schema=False)
        async def spa(full_path: str, request: Request):
            if full_path.startswith("api/"):
                return _error(404, "not_found", "Unknown API route", _rid(request))
            candidate = (static_dir / full_path).resolve()
            if full_path and candidate.is_file() and static_dir.resolve() in candidate.parents:
                return FileResponse(candidate)
            return FileResponse(index, headers={"Cache-Control": "no-cache"})

    return app


app = create_app()
