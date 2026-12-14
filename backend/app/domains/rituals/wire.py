"""Wire DTOs for S62 shared rituals."""

from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class CreateRitualRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1, max_length=80)
    preset_kind: str | None = Field(default=None, max_length=40)
    organizer_zone: str = Field(min_length=1, max_length=64)
    starts_at_local: str = Field(min_length=16, max_length=32)
    duration_minutes: int = Field(ge=5, le=240)
    recurrence: Literal["once", "weekly"] = "once"
    occurrence_count: int = Field(default=1, ge=1, le=8)
    member_ids: list[UUID] = Field(min_length=1, max_length=20)


class RitualMemberView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    principal_id: UUID
    role: str
    status: str


class OccurrenceView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    occurrence_id: UUID
    seq: int
    starts_at: datetime
    ends_at: datetime
    status: str
    checked_in_count: int
    my_checked_in: bool


class RitualView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ritual_id: UUID
    circle_id: UUID
    organizer_id: UUID
    title: str
    preset_kind: str | None
    organizer_zone: str
    duration_minutes: int
    recurrence: str
    status: str
    members: list[RitualMemberView]
    occurrences: list[OccurrenceView]


class RitualsListResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    rituals: list[RitualView]


class RitualDecisionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decision: Literal["accept", "decline", "withdraw"]


class CheckinView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    occurrence_id: UUID
    ritual_id: UUID
    principal_id: UUID
    checked_in_at: datetime
