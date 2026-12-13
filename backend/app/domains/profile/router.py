"""Thin FastAPI route for S15 PATCH /v1/me."""

from __future__ import annotations

from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request

from app.core.db.runtime import Database
from app.core.http.boundary import write_key
from app.core.http.wire import ERRORS
from app.core.security.context import Actor, authorize
from app.domains.profile import service
from app.domains.profile.wire import PatchMeRequest, PatchMeResponse

router = APIRouter(tags=["profile"])
_COMMON_ERRORS = {
    400: {"$ref": "#/components/responses/malformed"},
    401: {"$ref": "#/components/responses/unauthorized"},
    409: {"$ref": "#/components/responses/conflict"},
    422: {"$ref": "#/components/responses/invalid"},
    429: {"$ref": "#/components/responses/rate_limited"},
    500: {"$ref": "#/components/responses/internal_error"},
    503: {"$ref": "#/components/responses/unavailable"},
}
_PROFILE_ERRORS: dict[int | str, dict[str, Any]] = {
    code: desc for code, desc in _COMMON_ERRORS.items() if code in ERRORS or code == 429
}


def _database(request: Request) -> Database:
    db = getattr(request.app.state, "database", None)
    if not isinstance(db, Database):
        raise HTTPException(503)
    return db


@router.patch(
    "/me",
    status_code=200,
    response_model=PatchMeResponse,
    responses=_PROFILE_ERRORS,
)
async def patch_me(
    request: Request,
    payload: PatchMeRequest,
    idempotency_key: Annotated[UUID, Depends(write_key)],
    actor: Actor = Depends(authorize),  # noqa: B008
) -> PatchMeResponse:
    del idempotency_key
    return await service.patch_profile(_database(request), actor, payload)
