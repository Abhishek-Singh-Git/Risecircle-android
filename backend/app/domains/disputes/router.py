"""REST router for S53 user-facing dispute appeals and statements."""

from __future__ import annotations

from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request

from app.core.db.runtime import Database
from app.core.http.wire import ERRORS
from app.core.security.context import Actor, authorize
from app.domains.disputes import service
from app.domains.disputes.wire import (
    DisputeOpenRequest,
    DisputeStatementRequest,
    DisputeView,
)

router = APIRouter(tags=["disputes"])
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
_DISPUTE_ERRORS: dict[int | str, dict[str, Any]] = {
    code: desc for code, desc in _COMMON_ERRORS.items() if code in ERRORS or code == 429
}


def _database(request: Request) -> Database:
    db = getattr(request.app.state, "database", None)
    if not isinstance(db, Database):
        raise HTTPException(503)
    return db


@router.post(
    "/attempts/{attempt_id}/disputes",
    status_code=201,
    response_model=DisputeView,
    responses=_DISPUTE_ERRORS,
)
async def post_open_dispute(
    request: Request,
    attempt_id: UUID,
    payload: DisputeOpenRequest,
    actor: Annotated[Actor, Depends(authorize)],
) -> DisputeView:
    return await service.open_dispute(
        _database(request),
        actor=actor,
        attempt_id=attempt_id,
        statement=payload.statement,
    )


@router.get(
    "/attempts/{attempt_id}/disputes",
    response_model=DisputeView,
    responses=_DISPUTE_ERRORS,
)
async def get_attempt_dispute(
    request: Request,
    attempt_id: UUID,
    actor: Annotated[Actor, Depends(authorize)],
) -> DisputeView:
    return await service.get_attempt_dispute(_database(request), actor=actor, attempt_id=attempt_id)


@router.get(
    "/disputes/{case_id}",
    status_code=200,
    response_model=DisputeView,
    responses=_DISPUTE_ERRORS,
)
async def get_dispute(
    request: Request,
    case_id: UUID,
    actor: Annotated[Actor, Depends(authorize)],
) -> DisputeView:
    return await service.get_dispute(
        _database(request),
        actor=actor,
        case_id=case_id,
    )


@router.put(
    "/disputes/{case_id}/statement",
    status_code=200,
    response_model=DisputeView,
    responses=_DISPUTE_ERRORS,
)
async def put_dispute_statement(
    request: Request,
    case_id: UUID,
    payload: DisputeStatementRequest,
    actor: Annotated[Actor, Depends(authorize)],
) -> DisputeView:
    return await service.put_statement(
        _database(request),
        actor=actor,
        case_id=case_id,
        statement=payload.statement,
    )
