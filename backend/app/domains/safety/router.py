"""Public /v1 safety routes: reports and person blocks."""

from __future__ import annotations

import os
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response

from app.core.db.runtime import Database
from app.core.http.boundary import write_key
from app.core.http.wire import ERRORS
from app.core.security.context import Actor, authorize
from app.domains.safety import service
from app.domains.safety.wire import (
    BlockedListResponse,
    BlockStateResponse,
    ReportAcceptedResponse,
    ReportCreateRequest,
)

router = APIRouter(tags=["safety"])
_COMMON_ERRORS = {
    400: {"$ref": "#/components/responses/malformed"},
    401: {"$ref": "#/components/responses/unauthorized"},
    404: {"$ref": "#/components/responses/missing"},
    422: {"$ref": "#/components/responses/invalid"},
    429: {"$ref": "#/components/responses/rate_limited"},
    500: {"$ref": "#/components/responses/internal_error"},
    503: {"$ref": "#/components/responses/unavailable"},
}
_SAFETY_ERRORS: dict[int | str, dict[str, Any]] = {
    code: desc for code, desc in _COMMON_ERRORS.items() if code in ERRORS or code == 429
}


def _database(request: Request) -> Database:
    db = getattr(request.app.state, "database", None)
    if not isinstance(db, Database):
        raise HTTPException(503)
    return db


def _idempotency_secret() -> bytes:
    raw = os.getenv("LIMIT_HMAC_KEY", "").strip()
    if raw:
        return bytes.fromhex(raw)
    return b"dev-safety-idempotency-key-32bytes"


@router.post(
    "/reports",
    status_code=202,
    response_model=ReportAcceptedResponse,
    responses=_SAFETY_ERRORS,
)
async def create_report(
    request: Request,
    payload: ReportCreateRequest,
    actor: Annotated[Actor, Depends(authorize)],
    key: Annotated[UUID, Depends(write_key)],
) -> ReportAcceptedResponse:
    return await service.create_report(
        _database(request),
        actor=actor,
        idempotency_key=key,
        idempotency_secret=_idempotency_secret(),
        payload=payload,
    )


@router.put(
    "/blocks/{principal}",
    status_code=200,
    response_model=BlockStateResponse,
    responses=_SAFETY_ERRORS,
)
async def put_block(
    request: Request,
    principal: UUID,
    actor: Annotated[Actor, Depends(authorize)],
) -> BlockStateResponse:
    return await service.put_block(_database(request), actor=actor, blocked_principal=principal)


@router.delete("/blocks/{principal}", status_code=204, responses=_SAFETY_ERRORS)
async def delete_block(
    request: Request,
    principal: UUID,
    actor: Annotated[Actor, Depends(authorize)],
) -> Response:
    await service.delete_block(_database(request), actor=actor, blocked_principal=principal)
    return Response(status_code=204)


@router.get(
    "/blocks",
    status_code=200,
    response_model=BlockedListResponse,
    responses=_SAFETY_ERRORS,
)
async def list_blocks(
    request: Request,
    actor: Annotated[Actor, Depends(authorize)],
    limit: Annotated[int, Query(ge=1, le=50)] = 20,
) -> BlockedListResponse:
    return await service.list_blocks(_database(request), actor=actor, limit=limit)
