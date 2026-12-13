"""Typed DTOs for S11 session authentication and profile endpoints."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import Field

from app.core.http.wire import DTO


class LoginRequest(DTO):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=128)
    device_id: str | None = Field(default=None, min_length=1, max_length=128)


class RefreshRequest(DTO):
    refresh_token: str = Field(min_length=16, max_length=256)


class SessionTokensResponse(DTO):
    access_token: str = Field(max_length=4096)
    refresh_token: str = Field(max_length=256)
    expires_in: int = Field(ge=1)
    session_id: UUID


class MeProfileResponse(DTO):
    id: UUID
    email: str
    display_name: str
    zone: str
    state: str
    created_at: datetime
