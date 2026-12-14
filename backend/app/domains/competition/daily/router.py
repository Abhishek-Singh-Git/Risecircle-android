"""REST router for S57 daily score breakdown."""

from __future__ import annotations

from datetime import date
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request

from app.core.db.runtime import Database
from app.core.http.wire import ERRORS
from app.core.security.context import Actor, authorize
from app.domains.competition.daily import service
from app.domains.competition.daily.wire import DailyScoreView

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
_DAILY_ERRORS: dict[int | str, dict[str, Any]] = {
    code: desc for code, desc in _COMMON_ERRORS.items() if code in ERRORS or code == 429
}


def _database(request: Request) -> Database:
    db = getattr(request.app.state, "database", None)
    if not isinstance(db, Database):
        raise HTTPException(503)
    return db


@router.get(
    "/me/scores/{score_date}",
    status_code=200,
    response_model=DailyScoreView,
    responses=_DAILY_ERRORS,
)
async def get_my_scores(
    request: Request,
    score_date: date,
    circle_id: Annotated[UUID, Query()],
    actor: Annotated[Actor, Depends(authorize)],
) -> DailyScoreView:
    return await service.get_my_daily_score(
        _database(request),
        actor=actor,
        circle_id=circle_id,
        score_date=score_date,
    )
