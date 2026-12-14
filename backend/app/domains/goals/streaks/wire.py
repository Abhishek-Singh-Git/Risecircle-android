"""Wire DTOs for GET /v1/goals/{goal_id}/history."""

from __future__ import annotations

from datetime import date
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class GoalDayHistoryItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    local_date: date
    kept: bool
    amount: int
    target: int
    closed: bool


class GoalHistoryResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    goal_id: UUID
    current_streak: int
    projection_version: int
    items: list[GoalDayHistoryItem]
    next_cursor: str | None = None
