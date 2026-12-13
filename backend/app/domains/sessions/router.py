"""Thin FastAPI routes for S11 session auth and /me."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, Response

from app.core.db.runtime import Database
from app.core.http.wire import ERRORS
from app.core.security.context import Actor, SessionContext, authorize, authorize_session
from app.domains.profile import service as profile_service
from app.domains.profile.wire import ProfileView
from app.domains.sessions import service
from app.domains.sessions.wire import (
    LoginRequest,
    RefreshRequest,
    SessionTokensResponse,
)

router = APIRouter(tags=["sessions"])
_COMMON_ERRORS = {
    400: {"$ref": "#/components/responses/malformed"},
    401: {"$ref": "#/components/responses/unauthorized"},
    422: {"$ref": "#/components/responses/invalid"},
    429: {"$ref": "#/components/responses/rate_limited"},
    500: {"$ref": "#/components/responses/internal_error"},
    503: {"$ref": "#/components/responses/unavailable"},
}
_AUTH_ERRORS: dict[int | str, dict[str, Any]] = {
    code: desc for code, desc in _COMMON_ERRORS.items() if code in ERRORS or code == 429
}


def _database(request: Request) -> Database:
    db = getattr(request.app.state, "database", None)
    if not isinstance(db, Database):
        raise HTTPException(503)
    return db


@router.post(
    "/auth/login",
    status_code=200,
    response_model=SessionTokensResponse,
    responses=_AUTH_ERRORS,
)
async def login(request: Request, payload: LoginRequest) -> SessionTokensResponse:
    return await service.login(_database(request), payload)


@router.post(
    "/auth/refresh",
    status_code=200,
    response_model=SessionTokensResponse,
    responses=_AUTH_ERRORS,
)
async def refresh(request: Request, payload: RefreshRequest) -> SessionTokensResponse:
    return await service.refresh(_database(request), payload)


@router.post(
    "/auth/logout",
    status_code=204,
    responses=_AUTH_ERRORS,
)
async def logout(
    request: Request,
    ctx: SessionContext = Depends(authorize_session),  # noqa: B008
) -> Response:
    await service.logout(_database(request), ctx)
    return Response(status_code=204)


@router.post(
    "/auth/logout-all",
    status_code=204,
    responses=_AUTH_ERRORS,
)
async def logout_all(
    request: Request,
    ctx: SessionContext = Depends(authorize_session),  # noqa: B008
) -> Response:
    await service.logout_all(_database(request), ctx)
    return Response(status_code=204)


@router.get(
    "/me",
    status_code=200,
    response_model=ProfileView,
    responses=_AUTH_ERRORS,
)
async def read_me(
    request: Request,
    actor: Actor = Depends(authorize),  # noqa: B008
) -> ProfileView:
    return await profile_service.get_profile(_database(request), actor)
