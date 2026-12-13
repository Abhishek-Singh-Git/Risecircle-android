"""Public /v1 circles and pending join-request routes."""

from __future__ import annotations

import os
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, Response

from app.core.db.runtime import Database
from app.core.http.boundary import write_key
from app.core.http.wire import ERRORS
from app.core.security.context import Actor, authorize
from app.domains.circles import service
from app.domains.circles.wire import (
    CircleCreateRequest,
    CircleListResponse,
    CircleView,
    JoinRequestCreateRequest,
    JoinRequestListResponse,
    JoinRequestView,
    RotateSecretRequest,
    RotateSecretResponse,
)

service.register_circle_safety()

router = APIRouter(tags=["circles"])
_COMMON_ERRORS = {
    400: {"$ref": "#/components/responses/malformed"},
    401: {"$ref": "#/components/responses/unauthorized"},
    404: {"$ref": "#/components/responses/missing"},
    409: {"$ref": "#/components/responses/conflict"},
    422: {"$ref": "#/components/responses/invalid"},
    429: {"$ref": "#/components/responses/rate_limited"},
    500: {"$ref": "#/components/responses/internal_error"},
    503: {"$ref": "#/components/responses/unavailable"},
}
_CIRCLE_ERRORS: dict[int | str, dict[str, Any]] = {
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
    return b"dev-circles-idempotency-key-32b!"


@router.post("/circles", status_code=201, response_model=CircleView, responses=_CIRCLE_ERRORS)
async def create_circle(
    request: Request,
    payload: CircleCreateRequest,
    actor: Annotated[Actor, Depends(authorize)],
    key: Annotated[UUID, Depends(write_key)],
) -> CircleView:
    return await service.create_circle(
        _database(request),
        actor=actor,
        idempotency_key=key,
        idempotency_secret=_idempotency_secret(),
        payload=payload,
    )


@router.get(
    "/circles",
    status_code=200,
    response_model=CircleListResponse,
    responses=_CIRCLE_ERRORS,
)
async def list_circles(
    request: Request,
    actor: Annotated[Actor, Depends(authorize)],
) -> CircleListResponse:
    return await service.list_circles(_database(request), actor=actor)


@router.get(
    "/circles/{circle_id}",
    status_code=200,
    response_model=CircleView,
    responses=_CIRCLE_ERRORS,
)
async def get_circle(
    request: Request,
    circle_id: UUID,
    actor: Annotated[Actor, Depends(authorize)],
) -> CircleView:
    return await service.get_circle(_database(request), actor=actor, circle_id=circle_id)


@router.post(
    "/join-requests",
    status_code=201,
    response_model=JoinRequestView,
    responses=_CIRCLE_ERRORS,
)
async def create_join_request(
    request: Request,
    payload: JoinRequestCreateRequest,
    actor: Annotated[Actor, Depends(authorize)],
    key: Annotated[UUID, Depends(write_key)],
) -> JoinRequestView:
    return await service.create_join_request(
        _database(request),
        actor=actor,
        idempotency_key=key,
        idempotency_secret=_idempotency_secret(),
        payload=payload,
    )


@router.get(
    "/me/join-requests",
    status_code=200,
    response_model=JoinRequestListResponse,
    responses=_CIRCLE_ERRORS,
)
async def list_my_join_requests(
    request: Request,
    actor: Annotated[Actor, Depends(authorize)],
) -> JoinRequestListResponse:
    return await service.list_my_join_requests(_database(request), actor=actor)


@router.delete("/join-requests/{request_id}", status_code=204, responses=_CIRCLE_ERRORS)
async def withdraw_join_request(
    request: Request,
    request_id: UUID,
    actor: Annotated[Actor, Depends(authorize)],
) -> Response:
    await service.withdraw_join_request(_database(request), actor=actor, request_id=request_id)
    return Response(status_code=204)


@router.post(
    "/circles/{circle_id}/rotate-secret",
    status_code=200,
    response_model=RotateSecretResponse,
    responses=_CIRCLE_ERRORS,
)
async def rotate_circle_secret(
    request: Request,
    circle_id: UUID,
    payload: RotateSecretRequest,
    actor: Annotated[Actor, Depends(authorize)],
    key: Annotated[UUID, Depends(write_key)],
) -> RotateSecretResponse:
    return await service.rotate_circle_secret(
        _database(request),
        actor=actor,
        circle_id=circle_id,
        idempotency_key=key,
        idempotency_secret=_idempotency_secret(),
        payload=payload,
    )
