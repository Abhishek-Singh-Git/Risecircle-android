"""REST router for S62 shared rituals."""

from __future__ import annotations

from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request

from app.core.db.runtime import Database
from app.core.http.wire import ERRORS
from app.core.security.context import Actor, authorize
from app.domains.rituals import service
from app.domains.rituals.wire import (
    CheckinView,
    CreateRitualRequest,
    RitualDecisionRequest,
    RitualsListResponse,
    RitualView,
)

router = APIRouter(tags=["rituals"])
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
_RITUAL_ERRORS: dict[int | str, dict[str, Any]] = {
    code: desc for code, desc in _COMMON_ERRORS.items() if code in ERRORS or code == 429
}


def _database(request: Request) -> Database:
    db = getattr(request.app.state, "database", None)
    if not isinstance(db, Database):
        raise HTTPException(503)
    return db


@router.post(
    "/circles/{circle_id}/rituals",
    status_code=201,
    response_model=RitualView,
    responses=_RITUAL_ERRORS,
)
async def create_ritual(
    request: Request,
    circle_id: UUID,
    body: CreateRitualRequest,
    actor: Annotated[Actor, Depends(authorize)],
) -> RitualView:
    return await service.create_ritual(
        _database(request), actor=actor, circle_id=circle_id, body=body
    )


@router.get(
    "/me/rituals",
    status_code=200,
    response_model=RitualsListResponse,
    responses=_RITUAL_ERRORS,
)
async def list_my_rituals(
    request: Request,
    actor: Annotated[Actor, Depends(authorize)],
) -> RitualsListResponse:
    return await service.list_my_rituals(_database(request), actor=actor)


@router.post(
    "/rituals/{ritual_id}/decision",
    status_code=200,
    response_model=RitualView,
    responses=_RITUAL_ERRORS,
)
async def decide_ritual(
    request: Request,
    ritual_id: UUID,
    body: RitualDecisionRequest,
    actor: Annotated[Actor, Depends(authorize)],
) -> RitualView:
    return await service.decide_ritual(
        _database(request), actor=actor, ritual_id=ritual_id, body=body
    )


@router.post(
    "/rituals/{ritual_id}/cancel",
    status_code=200,
    response_model=RitualView,
    responses=_RITUAL_ERRORS,
)
async def cancel_ritual(
    request: Request,
    ritual_id: UUID,
    actor: Annotated[Actor, Depends(authorize)],
) -> RitualView:
    return await service.cancel_ritual(_database(request), actor=actor, ritual_id=ritual_id)


@router.post(
    "/occurrences/{occurrence_id}/check-in",
    status_code=200,
    response_model=CheckinView,
    responses=_RITUAL_ERRORS,
)
async def check_in_occurrence(
    request: Request,
    occurrence_id: UUID,
    actor: Annotated[Actor, Depends(authorize)],
) -> CheckinView:
    return await service.check_in_occurrence(
        _database(request), actor=actor, occurrence_id=occurrence_id
    )
