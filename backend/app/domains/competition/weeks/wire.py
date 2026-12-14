"""Wire DTOs for S58 weekly standings and lifetime progression."""

from __future__ import annotations

from datetime import date, datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.domains.competition.teams.wire import TeamStandingEntryView


class StandingEntryView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    principal_id: UUID
    rank: int
    score: int


class RankingsResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    circle_id: UUID
    week_start: date
    week_key: str
    revision: int
    provisional: bool
    format: Literal["individual", "pair", "team"] = "individual"
    entries: list[StandingEntryView]
    team_entries: list[TeamStandingEntryView] = Field(default_factory=list)


class WeekSummaryView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    week_start: date
    week_key: str
    revision: int
    provisional: bool


class WeeksListResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    weeks: list[WeekSummaryView]


class BadgeGrantView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    badge_code: str
    granted_at: datetime


class ProgressionView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    xp_total: int
    verified_win_count: int
    badges: list[BadgeGrantView]
