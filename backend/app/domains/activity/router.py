"""REST router for activity logs and /v1/me/feed."""

from __future__ import annotations

from datetime import date
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response

from app.core.db.runtime import Database
from app.core.http.wire import ERRORS
from app.core.security.context import Actor, authorize
from app.domains.activity import service
from app.domains.activity.wire import (
    ActivityLogCreateRequest,
    ActivityLogPatchRequest,
    ActivityLogView,
    FeedResponse,
)

router = APIRouter(tags=["activity"])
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
_ACTIVITY_ERRORS: dict[int | str, dict[str, Any]] = {
    code: desc for code, desc in _COMMON_ERRORS.items() if code in ERRORS or code == 429
}


def _database(request: Request) -> Database:
    db = getattr(request.app.state, "database", None)
    if not isinstance(db, Database):
        raise HTTPException(503)
    return db


@router.post(
    "/goals/{goal_id}/logs",
    status_code=201,
    response_model=ActivityLogView,
    responses=_ACTIVITY_ERRORS,
)
async def post_goal_log(
    request: Request,
    goal_id: UUID,
    payload: ActivityLogCreateRequest,
    actor: Annotated[Actor, Depends(authorize)],
) -> ActivityLogView:
    return await service.create_log(
        _database(request), actor=actor, goal_id=goal_id, payload=payload
    )


@router.patch(
    "/logs/{log_id}",
    status_code=200,
    response_model=ActivityLogView,
    responses=_ACTIVITY_ERRORS,
)
async def patch_log(
    request: Request,
    log_id: UUID,
    payload: ActivityLogPatchRequest,
    actor: Annotated[Actor, Depends(authorize)],
) -> ActivityLogView:
    return await service.patch_log(_database(request), actor=actor, log_id=log_id, payload=payload)


@router.delete("/logs/{log_id}", status_code=204, responses=_ACTIVITY_ERRORS)
async def delete_log(
    request: Request,
    log_id: UUID,
    actor: Annotated[Actor, Depends(authorize)],
) -> Response:
    await service.delete_log(_database(request), actor=actor, log_id=log_id)
    return Response(status_code=204)


@router.get("/me/feed", status_code=200, response_model=FeedResponse, responses=_ACTIVITY_ERRORS)
async def get_me_feed(
    request: Request,
    actor: Annotated[Actor, Depends(authorize)],
    date_param: Annotated[date | None, Query(alias="date")] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> FeedResponse:
    return await service.get_feed(
        _database(request), actor=actor, feed_date=date_param, limit=limit
    )
