"""Wire DTOs for S59 consenting pairs, teams, invitations, and format rankings."""

from __future__ import annotations

from datetime import date, datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class CreateTeamRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    format: Literal["pair", "team"]
    week: date
    member_ids: list[UUID] = Field(min_length=1, max_length=10)
    name: str | None = Field(default=None, max_length=64)


class TeamRosterView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    team_id: UUID
    roster_id: UUID
    circle_id: UUID
    week_start: date
    format: Literal["pair", "team"]
    name: str | None
    target_size: int
    locked_denominator: int | None
    status: str
    active_member_count: int
    pending_invite_count: int


class TeamInviteView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    invite_id: UUID
    roster_id: UUID
    team_id: UUID
    circle_id: UUID
    week_start: date
    format: Literal["pair", "team"]
    team_name: str | None
    inviter_id: UUID
    status: str
    created_at: datetime
    decided_at: datetime | None


class TeamInvitesResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    invites: list[TeamInviteView]


class TeamInviteDecisionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decision: Literal["accept", "decline"]


class TeamStandingEntryView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    roster_id: UUID
    team_id: UUID
    team_name: str | None
    rank: int
    display_score: float
    numerator: int
    denominator: int
