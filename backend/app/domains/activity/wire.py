"""Wire DTOs for activity logs and /v1/me/feed."""

from __future__ import annotations

from datetime import date, datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class ActivityLogCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    client_uuid: UUID
    amount: int = Field(ge=1, le=10000)
    date: date


class ActivityLogPatchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    amount: int = Field(ge=1, le=10000)
    version: int = Field(ge=1)


class ActivityLogView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: UUID
    goal_id: UUID
    instance_id: UUID
    client_uuid: UUID
    local_date: date
    amount: int
    version: int
    logged_at: datetime
    updated_at: datetime
    instance_logged_total: int
    instance_kept: bool


class FeedItemView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: UUID
    goal_id: UUID
    goal_title: str
    unit: str
    local_date: date
    amount: int
    version: int
    logged_at: datetime


class FeedResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    local_date: date
    items: list[FeedItemView]
    next_cursor: str | None = None
