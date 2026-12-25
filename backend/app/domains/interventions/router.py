"""REST router for S38 intervention rules and episode dismissal."""

from __future__ import annotations

from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request

from app.core.db.runtime import Database
from app.core.http.wire import ERRORS
from app.core.security.context import Actor, authorize
from app.domains.interventions import service
from app.domains.interventions.wire import (
    EpisodeDismissResponse,
    EpisodeListResponse,
    InterventionRulesPutRequest,
    InterventionRulesResponse,
)

router = APIRouter(tags=["interventions"])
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
_INTERVENTION_ERRORS: dict[int | str, dict[str, Any]] = {
    code: desc for code, desc in _COMMON_ERRORS.items() if code in ERRORS or code == 429
}


def _database(request: Request) -> Database:
    db = getattr(request.app.state, "database", None)
    if not isinstance(db, Database):
        raise HTTPException(503)
    return db


@router.get(
    "/me/intervention-rules",
    status_code=200,
    response_model=InterventionRulesResponse,
    responses=_INTERVENTION_ERRORS,
)
async def get_me_intervention_rules(
    request: Request,
    actor: Annotated[Actor, Depends(authorize)],
) -> InterventionRulesResponse:
    return await service.get_intervention_rules(_database(request), actor=actor)


@router.put(
    "/me/intervention-rules",
    status_code=200,
    response_model=InterventionRulesResponse,
    responses=_INTERVENTION_ERRORS,
)
async def put_me_intervention_rules(
    request: Request,
    payload: InterventionRulesPutRequest,
    actor: Annotated[Actor, Depends(authorize)],
) -> InterventionRulesResponse:
    return await service.put_intervention_rules(_database(request), actor=actor, payload=payload)


@router.get(
    "/me/episodes",
    status_code=200,
    response_model=EpisodeListResponse,
    responses=_INTERVENTION_ERRORS,
)
async def get_me_episodes(
    request: Request,
    actor: Annotated[Actor, Depends(authorize)],
    include_dismissed: bool = False,
    limit: Annotated[int, Query(ge=1, le=50)] = 20,
) -> EpisodeListResponse:
    return await service.list_episodes(
        _database(request),
        actor=actor,
        include_dismissed=include_dismissed,
        limit=limit,
    )


@router.post(
    "/episodes/{episode_id}/dismiss",
    status_code=200,
    response_model=EpisodeDismissResponse,
    responses=_INTERVENTION_ERRORS,
)
async def post_dismiss_episode(
    request: Request,
    episode_id: UUID,
    actor: Annotated[Actor, Depends(authorize)],
) -> EpisodeDismissResponse:
    return await service.dismiss_episode(_database(request), actor=actor, episode_id=episode_id)
