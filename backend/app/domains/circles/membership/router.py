"""Public /v1 circle membership, admission, transfer, and disband routes."""

from __future__ import annotations

import os
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request

from app.core.db.runtime import Database
from app.core.http.boundary import write_key
from app.core.http.wire import ERRORS
from app.core.security.context import Actor, authorize
from app.domains.circles.membership import service
from app.domains.circles.membership.wire import (
    CircleJoinRequestListResponse,
    JoinDecisionRequest,
    JoinDecisionResponse,
    MemberListResponse,
    MembershipMutationResponse,
    RemoveMemberRequest,
    TransferListResponse,
    TransferOfferRequest,
    TransferOfferView,
)

router = APIRouter(tags=["circles"])
_COMMON_ERRORS = {
    400: {"$ref": "#/components/responses/malformed"},
    401: {"$ref": "#/components/responses/unauthorized"},
    403: {"$ref": "#/components/responses/forbidden"},
    404: {"$ref": "#/components/responses/missing"},
    409: {"$ref": "#/components/responses/conflict"},
    422: {"$ref": "#/components/responses/invalid"},
    429: {"$ref": "#/components/responses/rate_limited"},
    500: {"$ref": "#/components/responses/internal_error"},
    503: {"$ref": "#/components/responses/unavailable"},
}
_MEM_ERRORS: dict[int | str, dict[str, Any]] = {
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


@router.get(
    "/circles/{circle_id}/members",
    status_code=200,
    response_model=MemberListResponse,
    responses=_MEM_ERRORS,
)
async def list_members(
    request: Request,
    circle_id: UUID,
    actor: Annotated[Actor, Depends(authorize)],
) -> MemberListResponse:
    return await service.list_members(_database(request), actor=actor, circle_id=circle_id)


@router.get(
    "/circles/{circle_id}/requests",
    status_code=200,
    response_model=CircleJoinRequestListResponse,
    responses=_MEM_ERRORS,
)
async def list_circle_requests(
    request: Request,
    circle_id: UUID,
    actor: Annotated[Actor, Depends(authorize)],
) -> CircleJoinRequestListResponse:
    return await service.list_circle_requests(_database(request), actor=actor, circle_id=circle_id)


@router.post(
    "/join-requests/{request_id}/decision",
    status_code=200,
    response_model=JoinDecisionResponse,
    responses=_MEM_ERRORS,
)
async def decide_join_request(
    request: Request,
    request_id: UUID,
    payload: JoinDecisionRequest,
    actor: Annotated[Actor, Depends(authorize)],
    key: Annotated[UUID, Depends(write_key)],
) -> JoinDecisionResponse:
    return await service.decide_join_request(
        _database(request),
        actor=actor,
        request_id=request_id,
        idempotency_key=key,
        idempotency_secret=_idempotency_secret(),
        payload=payload,
    )


@router.post(
    "/circles/{circle_id}/leave",
    status_code=200,
    response_model=MembershipMutationResponse,
    responses=_MEM_ERRORS,
)
async def leave_circle(
    request: Request,
    circle_id: UUID,
    actor: Annotated[Actor, Depends(authorize)],
    key: Annotated[UUID, Depends(write_key)],
) -> MembershipMutationResponse:
    return await service.leave_circle(
        _database(request),
        actor=actor,
        circle_id=circle_id,
        idempotency_key=key,
        idempotency_secret=_idempotency_secret(),
    )


@router.post(
    "/circles/{circle_id}/remove",
    status_code=200,
    response_model=MembershipMutationResponse,
    responses=_MEM_ERRORS,
)
async def remove_member(
    request: Request,
    circle_id: UUID,
    payload: RemoveMemberRequest,
    actor: Annotated[Actor, Depends(authorize)],
    key: Annotated[UUID, Depends(write_key)],
) -> MembershipMutationResponse:
    return await service.remove_member(
        _database(request),
        actor=actor,
        circle_id=circle_id,
        idempotency_key=key,
        idempotency_secret=_idempotency_secret(),
        payload=payload,
    )


@router.post(
    "/circles/{circle_id}/transfer",
    status_code=201,
    response_model=TransferOfferView,
    responses=_MEM_ERRORS,
)
async def offer_transfer(
    request: Request,
    circle_id: UUID,
    payload: TransferOfferRequest,
    actor: Annotated[Actor, Depends(authorize)],
    key: Annotated[UUID, Depends(write_key)],
) -> TransferOfferView:
    return await service.offer_transfer(
        _database(request),
        actor=actor,
        circle_id=circle_id,
        idempotency_key=key,
        idempotency_secret=_idempotency_secret(),
        payload=payload,
    )


@router.post(
    "/transfers/{offer_id}/accept",
    status_code=200,
    response_model=MembershipMutationResponse,
    responses=_MEM_ERRORS,
)
async def accept_transfer(
    request: Request,
    offer_id: UUID,
    actor: Annotated[Actor, Depends(authorize)],
    key: Annotated[UUID, Depends(write_key)],
) -> MembershipMutationResponse:
    return await service.accept_transfer(
        _database(request),
        actor=actor,
        offer_id=offer_id,
        idempotency_key=key,
        idempotency_secret=_idempotency_secret(),
    )


@router.get(
    "/me/transfers",
    status_code=200,
    response_model=TransferListResponse,
    responses=_MEM_ERRORS,
)
async def list_my_transfers(
    request: Request,
    actor: Annotated[Actor, Depends(authorize)],
) -> TransferListResponse:
    return await service.list_my_transfers(_database(request), actor=actor)


@router.post(
    "/circles/{circle_id}/disband",
    status_code=200,
    response_model=MembershipMutationResponse,
    responses=_MEM_ERRORS,
)
async def disband_circle(
    request: Request,
    circle_id: UUID,
    actor: Annotated[Actor, Depends(authorize)],
    key: Annotated[UUID, Depends(write_key)],
) -> MembershipMutationResponse:
    return await service.disband_circle(
        _database(request),
        actor=actor,
        circle_id=circle_id,
        idempotency_key=key,
        idempotency_secret=_idempotency_secret(),
    )
