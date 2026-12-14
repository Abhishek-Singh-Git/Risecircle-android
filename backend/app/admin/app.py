"""Isolated workforce administration ASGI entry point."""

from __future__ import annotations

import asyncio
import os
from collections.abc import AsyncIterator
from contextlib import AsyncExitStack, asynccontextmanager
from pathlib import Path

import httpx
from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse
from starlette.exceptions import HTTPException
from starlette.templating import Jinja2Templates

from app.admin.config import AdminSettings, load_admin_settings
from app.admin.disputes import admin_disputes_router
from app.admin.router import _SECURITY_HEADERS, build_admin_router
from app.admin.safety.router import build_safety_admin_router
from app.core.config import ConfigurationError
from app.core.db.runtime import Database

_TEMPLATES = Jinja2Templates(directory=str(Path(__file__).resolve().parent / "templates"))


def create_admin_app(
    *,
    settings: AdminSettings | None = None,
    oidc_transport: httpx.AsyncBaseTransport | None = None,
) -> FastAPI:
    if os.getenv("DB_MIGRATOR_PASSWORD") or os.getenv("POSTGRES_PASSWORD"):
        raise ConfigurationError("privileged database credentials in admin API")
    resolved = load_admin_settings() if settings is None else settings

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        stack = AsyncExitStack()
        try:
            async with asyncio.timeout(10):
                database = Database("restricted_admin")
                stack.push_async_callback(database.engine.dispose)
                app.state.database = database
            yield
        finally:
            async with asyncio.timeout(10):
                await stack.aclose()

    app = FastAPI(
        title="RiseCircle Workforce Admin",
        version="1.0.0",
        lifespan=lifespan,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
        debug=False,
        redirect_slashes=False,
    )

    @app.exception_handler(HTTPException)
    async def admin_http_error(request: Request, exc: HTTPException) -> HTMLResponse:
        reason = exc.detail if isinstance(exc.detail, str) else "access_denied"
        resp = _TEMPLATES.TemplateResponse(
            request,
            "error.html",
            {"status_code": exc.status_code, "reason": reason},
            status_code=exc.status_code,
        )
        for header, value in _SECURITY_HEADERS.items():
            resp.headers[header] = value
        return resp

    app.include_router(build_safety_admin_router(resolved))
    app.include_router(admin_disputes_router)
    app.include_router(build_admin_router(resolved, oidc_transport=oidc_transport))
    return app
