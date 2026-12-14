"""REST router for S58 weekly standings and lifetime progression."""

from __future__ import annotations

from datetime import date
from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request

from app.core.db.runtime import Database
from app.core.http.wire import ERRORS
from app.core.security.context import Actor, authorize
from app.domains.competition.weeks import service
from app.domains.competition.weeks.wire import (
    ProgressionView,
    RankingsResponse,
    WeeksListResponse,
)

router = APIRouter(tags=["competition"])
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
_WEEKS_ERRORS: dict[int | str, dict[str, Any]] = {
    code: desc for code, desc in _COMMON_ERRORS.items() if code in ERRORS or code == 429
}


def _database(request: Request) -> Database:
    db = getattr(request.app.state, "database", None)
    if not isinstance(db, Database):
        raise HTTPException(503)
    return db


@router.get(
    "/circles/{circle_id}/rankings",
    status_code=200,
    response_model=RankingsResponse,
    responses=_WEEKS_ERRORS,
)
async def get_circle_rankings(
    request: Request,
    circle_id: UUID,
    actor: Annotated[Actor, Depends(authorize)],
    week: Annotated[date | None, Query()] = None,
    format: Annotated[Literal["individual", "pair", "team"], Query()] = "individual",
) -> RankingsResponse:
    return await service.get_circle_rankings(
        _database(request),
        actor=actor,
        circle_id=circle_id,
        week_start=week,
        fmt=format,
    )


@router.get(
    "/circles/{circle_id}/rankings/weeks",
    status_code=200,
    response_model=WeeksListResponse,
    responses=_WEEKS_ERRORS,
)
async def get_circle_ranking_weeks(
    request: Request,
    circle_id: UUID,
    actor: Annotated[Actor, Depends(authorize)],
) -> WeeksListResponse:
    return await service.list_circle_weeks(_database(request), actor=actor, circle_id=circle_id)


@router.get(
    "/me/progression",
    status_code=200,
    response_model=ProgressionView,
    responses=_WEEKS_ERRORS,
)
async def get_my_progression(
    request: Request,
    actor: Annotated[Actor, Depends(authorize)],
) -> ProgressionView:
    return await service.get_my_progression(_database(request), actor=actor)
