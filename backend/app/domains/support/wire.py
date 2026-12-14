"""Wire DTOs for S37 bounded nudges, reminders, and partner alerts."""

from __future__ import annotations

from datetime import date, datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

SupportKind = Literal["nudge", "reminder", "partner_alert"]


class NudgeCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    message: str = Field(min_length=1, max_length=160)
    version: int = Field(ge=1)
    effect_id: UUID | None = None


class NudgeSendResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action_id: UUID
    effect_id: UUID
    contract_id: UUID
    remaining_sender_daily: int
    remaining_target_daily: int
    created_at: datetime


class SupportActionView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action_id: UUID
    effect_id: UUID
    kind: SupportKind
    circle_id: UUID
    contract_id: UUID | None = None
    sender_id: UUID | None = None
    target_id: UUID
    message: str
    local_date: date
    created_at: datetime


class SupportListResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    actions: list[SupportActionView]
    remaining_nudge_receive_today: int
    remaining_nudge_send_today: int
