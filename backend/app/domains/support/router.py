"""REST router for S37 bounded nudges and support inbox."""

from __future__ import annotations

from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request

from app.core.db.runtime import Database
from app.core.http.wire import ERRORS
from app.core.security.context import Actor, authorize
from app.domains.support import service
from app.domains.support.wire import (
    NudgeCreateRequest,
    NudgeSendResponse,
    SupportListResponse,
)

router = APIRouter(tags=["support"])
_COMMON_ERRORS = {
    400: {"$ref": "#/components/responses/malformed"},
    401: {"$ref": "#/components/responses/unauthorized"},
    403: {"$ref": "#/components/responses/forbidden"},
    404: {"$ref": "#/components/responses/not_found"},
    409: {"$ref": "#/components/responses/conflict"},
    422: {"$ref": "#/components/responses/invalid"},
    429: {"$ref": "#/components/responses/rate_limited"},
    500: {"$ref": "#/components/responses/internal_error"},
    503: {"$ref": "#/components/responses/unavailable"},
}
_SUPPORT_ERRORS: dict[int | str, dict[str, Any]] = {
    code: desc for code, desc in _COMMON_ERRORS.items() if code in ERRORS or code == 429
}


def _database(request: Request) -> Database:
    db = getattr(request.app.state, "database", None)
    if not isinstance(db, Database):
        raise HTTPException(503)
    return db


@router.post(
    "/contracts/{contract_id}/nudges",
    status_code=201,
    response_model=NudgeSendResponse,
    responses=_SUPPORT_ERRORS,
)
async def post_contract_nudge(
    request: Request,
    contract_id: UUID,
    payload: NudgeCreateRequest,
    actor: Annotated[Actor, Depends(authorize)],
) -> NudgeSendResponse:
    return await service.send_nudge(
        _database(request), actor=actor, contract_id=contract_id, payload=payload
    )


@router.get(
    "/me/support",
    status_code=200,
    response_model=SupportListResponse,
    responses=_SUPPORT_ERRORS,
)
async def get_my_support(
    request: Request,
    actor: Annotated[Actor, Depends(authorize)],
) -> SupportListResponse:
    return await service.list_my_support(_database(request), actor=actor)
