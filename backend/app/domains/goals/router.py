"""REST router for private goals and /v1/me/today."""

from __future__ import annotations

from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, Response

from app.core.db.runtime import Database
from app.core.http.wire import ERRORS
from app.core.security.context import Actor, authorize
from app.domains.goals import service
from app.domains.goals.streaks import service as streaks_service
from app.domains.goals.streaks.wire import GoalHistoryResponse
from app.domains.goals.wire import (
    GoalCreateRequest,
    GoalListResponse,
    GoalUpdateRequest,
    GoalView,
    TodayResponse,
)

router = APIRouter(tags=["goals"])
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
_GOAL_ERRORS: dict[int | str, dict[str, Any]] = {
    code: desc for code, desc in _COMMON_ERRORS.items() if code in ERRORS or code == 429
}


def _database(request: Request) -> Database:
    db = getattr(request.app.state, "database", None)
    if not isinstance(db, Database):
        raise HTTPException(503)
    return db


@router.post("/goals", status_code=201, response_model=GoalView, responses=_GOAL_ERRORS)
async def post_goal(
    request: Request,
    payload: GoalCreateRequest,
    actor: Annotated[Actor, Depends(authorize)],
) -> GoalView:
    return await service.create_goal(_database(request), actor=actor, payload=payload)


@router.get("/goals", status_code=200, response_model=GoalListResponse, responses=_GOAL_ERRORS)
async def get_goals(
    request: Request,
    actor: Annotated[Actor, Depends(authorize)],
) -> GoalListResponse:
    return await service.list_goals(_database(request), actor=actor)


@router.get("/goals/{goal_id}", status_code=200, response_model=GoalView, responses=_GOAL_ERRORS)
async def get_goal(
    request: Request,
    goal_id: UUID,
    actor: Annotated[Actor, Depends(authorize)],
) -> GoalView:
    return await service.get_goal(_database(request), actor=actor, goal_id=goal_id)


@router.patch("/goals/{goal_id}", status_code=200, response_model=GoalView, responses=_GOAL_ERRORS)
async def patch_goal(
    request: Request,
    goal_id: UUID,
    payload: GoalUpdateRequest,
    actor: Annotated[Actor, Depends(authorize)],
) -> GoalView:
    return await service.update_goal(
        _database(request), actor=actor, goal_id=goal_id, payload=payload
    )


@router.delete("/goals/{goal_id}", status_code=204, responses=_GOAL_ERRORS)
async def delete_goal(
    request: Request,
    goal_id: UUID,
    actor: Annotated[Actor, Depends(authorize)],
) -> Response:
    await service.delete_goal(_database(request), actor=actor, goal_id=goal_id)
    return Response(status_code=204)


@router.get("/me/today", status_code=200, response_model=TodayResponse, responses=_GOAL_ERRORS)
async def get_me_today(
    request: Request,
    actor: Annotated[Actor, Depends(authorize)],
) -> TodayResponse:
    return await service.get_today(_database(request), actor=actor)


@router.get(
    "/goals/{goal_id}/history",
    status_code=200,
    response_model=GoalHistoryResponse,
    responses=_GOAL_ERRORS,
)
async def get_goal_history(
    request: Request,
    goal_id: UUID,
    actor: Annotated[Actor, Depends(authorize)],
) -> GoalHistoryResponse:
    return await streaks_service.get_goal_history(_database(request), actor=actor, goal_id=goal_id)
