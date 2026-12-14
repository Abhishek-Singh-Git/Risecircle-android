"""Wire DTOs for S39 isolated timeout leases and overrides."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class TimeoutCreateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    app_ref: str = Field(min_length=3, max_length=160)
    duration_seconds: int = Field(ge=60, le=1800)
    episode_id: UUID
    version: int = Field(ge=1)
    activation_id: UUID | None = None
    device_capable: bool = True


class TimeoutLeaseOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    lease_id: UUID
    activation_id: UUID
    contract_id: UUID
    episode_id: UUID
    app_ref: str
    duration_seconds: int
    status: str
    started_at: datetime
    expires_at: datetime
    remaining_daily_timeouts: int
    queued: bool = False
    position: int | None = None


class TimeoutListOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    leases: list[TimeoutLeaseOut]
    remaining_daily_timeouts: int


class TimeoutOverrideOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    lease_id: UUID
    status: str
    ended_at: datetime
