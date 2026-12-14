"""REST router for S51 human review verdict submission."""

from __future__ import annotations

from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request

from app.core.db.runtime import Database
from app.core.http.wire import ERRORS
from app.core.security.context import Actor, authorize
from app.domains.challenges.resolution import service
from app.domains.challenges.resolution.wire import AttemptResultView, ReviewVoteRequest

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
_RESOLUTION_ERRORS: dict[int | str, dict[str, Any]] = {
    code: desc for code, desc in _COMMON_ERRORS.items() if code in ERRORS or code == 429
}


def _database(request: Request) -> Database:
    db = getattr(request.app.state, "database", None)
    if not isinstance(db, Database):
        raise HTTPException(503)
    return db


@router.post(
    "/attempts/{attempt_id}/review",
    status_code=200,
    response_model=AttemptResultView,
    responses=_RESOLUTION_ERRORS,
)
async def post_review_attempt(
    request: Request,
    attempt_id: UUID,
    payload: ReviewVoteRequest,
    actor: Annotated[Actor, Depends(authorize)],
) -> AttemptResultView:
    return await service.submit_human_review(
        _database(request),
        actor=actor,
        attempt_id=attempt_id,
        verdict=payload.verdict,
        expected_version=payload.expected_version,
    )
