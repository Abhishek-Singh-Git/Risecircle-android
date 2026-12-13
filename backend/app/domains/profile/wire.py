"""Typed DTOs for S15 profile civil time and scheduled timezone changes."""

from __future__ import annotations

from datetime import date, datetime
from uuid import UUID

from pydantic import Field

from app.core.http.wire import DTO, Version


class ProfileView(DTO):
    id: UUID
    email: str
    display_name: str
    zone: str
    state: str
    version: Version
    created_at: datetime
    server_time: datetime
    local_date: date
    pending_zone: str | None = None
    pending_effective_at: datetime | None = None


class PatchMeRequest(DTO):
    display_name: str | None = Field(default=None, min_length=1, max_length=50)
    zone: str | None = Field(default=None, min_length=1, max_length=64)
    version: Version


class PatchMeResponse(DTO):
    profile: ProfileView
    effective_at: datetime
    server_time: datetime
    local_date: date
    travel_gap_days: int = Field(default=0, ge=0)
