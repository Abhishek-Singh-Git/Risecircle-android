"""REST router for S59 consenting pairs, teams, and team invitations."""

from __future__ import annotations

from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request

from app.core.db.runtime import Database
from app.core.http.wire import ERRORS
from app.core.security.context import Actor, authorize
from app.domains.competition.teams import service
from app.domains.competition.teams.wire import (
    CreateTeamRequest,
    TeamInviteDecisionRequest,
    TeamInvitesResponse,
    TeamInviteView,
    TeamRosterView,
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
_TEAM_ERRORS: dict[int | str, dict[str, Any]] = {
    code: desc for code, desc in _COMMON_ERRORS.items() if code in ERRORS or code == 429
}


def _database(request: Request) -> Database:
    db = getattr(request.app.state, "database", None)
    if not isinstance(db, Database):
        raise HTTPException(503)
    return db


@router.post(
    "/circles/{circle_id}/teams",
    status_code=201,
    response_model=TeamRosterView,
    responses=_TEAM_ERRORS,
)
async def create_team(
    request: Request,
    circle_id: UUID,
    body: CreateTeamRequest,
    actor: Annotated[Actor, Depends(authorize)],
) -> TeamRosterView:
    return await service.create_team_roster(
        _database(request), actor=actor, circle_id=circle_id, body=body
    )


@router.get(
    "/me/team-invites",
    status_code=200,
    response_model=TeamInvitesResponse,
    responses=_TEAM_ERRORS,
)
async def list_my_team_invites(
    request: Request,
    actor: Annotated[Actor, Depends(authorize)],
) -> TeamInvitesResponse:
    return await service.list_my_team_invites(_database(request), actor=actor)


@router.post(
    "/team-invites/{invite_id}/decision",
    status_code=200,
    response_model=TeamInviteView,
    responses=_TEAM_ERRORS,
)
async def decide_team_invite(
    request: Request,
    invite_id: UUID,
    body: TeamInviteDecisionRequest,
    actor: Annotated[Actor, Depends(authorize)],
) -> TeamInviteView:
    return await service.decide_team_invite(
        _database(request), actor=actor, invite_id=invite_id, body=body
    )
