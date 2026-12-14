"""Wire DTOs for S58 weekly standings and lifetime progression."""

from __future__ import annotations

from datetime import date, datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict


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
    entries: list[StandingEntryView]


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
