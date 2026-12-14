"""REST router for S44 challenges and participation transitions."""

from __future__ import annotations

from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request

from app.core.db.runtime import Database
from app.core.http.wire import ERRORS
from app.core.security.context import Actor, authorize
from app.domains.challenges import service
from app.domains.challenges.views.service import ChallengeViewFilter, list_challenges_by_view
from app.domains.challenges.wire import (
    AttemptDecisionRequest,
    AttemptView,
    ChallengeCreateRequest,
    ChallengeListResponse,
    ChallengeView,
)

router = APIRouter(tags=["challenges"])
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
_CHALLENGE_ERRORS: dict[int | str, dict[str, Any]] = {
    code: desc for code, desc in _COMMON_ERRORS.items() if code in ERRORS or code == 429
}


def _database(request: Request) -> Database:
    db = getattr(request.app.state, "database", None)
    if not isinstance(db, Database):
        raise HTTPException(503)
    return db


@router.post(
    "/circles/{circle_id}/challenges",
    status_code=201,
    response_model=ChallengeView,
    responses=_CHALLENGE_ERRORS,
)
async def post_create_challenge(
    request: Request,
    circle_id: UUID,
    payload: ChallengeCreateRequest,
    actor: Annotated[Actor, Depends(authorize)],
) -> ChallengeView:
    return await service.create_challenge(
        _database(request), actor=actor, circle_id=circle_id, payload=payload
    )


@router.get(
    "/me/challenges",
    status_code=200,
    response_model=ChallengeListResponse,
    responses=_CHALLENGE_ERRORS,
)
async def get_my_challenges(
    request: Request,
    actor: Annotated[Actor, Depends(authorize)],
    view: Annotated[ChallengeViewFilter | None, Query()] = None,
) -> ChallengeListResponse:
    return await list_challenges_by_view(_database(request), actor=actor, view=view)


@router.get(
    "/attempts/{attempt_id}",
    status_code=200,
    response_model=AttemptView,
    responses=_CHALLENGE_ERRORS,
)
async def get_attempt(
    request: Request,
    attempt_id: UUID,
    actor: Annotated[Actor, Depends(authorize)],
) -> AttemptView:
    return await service.get_attempt(_database(request), actor=actor, attempt_id=attempt_id)


@router.post(
    "/attempts/{attempt_id}/decision",
    status_code=200,
    response_model=AttemptView,
    responses=_CHALLENGE_ERRORS,
)
async def post_decide_attempt(
    request: Request,
    attempt_id: UUID,
    payload: AttemptDecisionRequest,
    actor: Annotated[Actor, Depends(authorize)],
) -> AttemptView:
    return await service.decide_attempt(
        _database(request), actor=actor, attempt_id=attempt_id, payload=payload
    )
