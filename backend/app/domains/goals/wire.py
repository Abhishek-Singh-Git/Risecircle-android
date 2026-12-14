"""Wire DTOs for private goals and /v1/me/today."""

from __future__ import annotations

from datetime import date, datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

GoalUnit = Literal["count", "minutes"]


class GoalCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1, max_length=100)
    target: int = Field(ge=1, le=10000)
    unit: GoalUnit


class GoalUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str | None = Field(default=None, min_length=1, max_length=100)
    target: int | None = Field(default=None, ge=1, le=10000)
    version: int = Field(ge=1)


class GoalView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: UUID
    title: str
    target: int
    next_day_target: int | None = None
    unit: GoalUnit
    version: int
    created_local_date: date
    created_at: datetime
    updated_at: datetime


class GoalListResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[GoalView]


class GoalInstanceView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: UUID
    goal_id: UUID
    title: str
    local_date: date
    target_snapshot: int
    unit: GoalUnit
    logged_total: int
    kept: bool
    current_streak: int = 0
    projection_version: int = 1


class TodayResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    local_date: date
    instances: list[GoalInstanceView]
