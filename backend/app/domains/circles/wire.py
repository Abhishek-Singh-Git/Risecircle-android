"""Wire DTOs for circles and pending join requests."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import Field, field_validator

from app.core.http.wire import DTO, Version
from app.domains.circles.security import normalize_circle_name


class CircleCreateRequest(DTO):
    name: str = Field(min_length=3, max_length=64)
    capacity: int = Field(ge=2, le=20)
    password: str = Field(min_length=12, max_length=128)

    @field_validator("name")
    @classmethod
    def _validate_name(cls, value: str) -> str:
        display, _ = normalize_circle_name(value)
        return display


class CircleView(DTO):
    id: UUID
    name: str
    capacity: int
    invite_generation: int
    leader_id: UUID
    role: str
    member_count: int
    version: Version
    created_at: datetime


class CircleListResponse(DTO):
    items: list[CircleView]
    next_cursor: str | None
    server_time: datetime


class JoinRequestCreateRequest(DTO):
    name: str = Field(min_length=3, max_length=64)
    password: str = Field(min_length=12, max_length=128)

    @field_validator("name")
    @classmethod
    def _validate_name(cls, value: str) -> str:
        display, _ = normalize_circle_name(value)
        return display


class JoinRequestView(DTO):
    id: UUID
    circle_id: UUID
    status: str
    invite_generation: int
    expires_at: datetime
    created_at: datetime


class JoinRequestListResponse(DTO):
    items: list[JoinRequestView]
    next_cursor: str | None
    server_time: datetime


class RotateSecretRequest(DTO):
    password: str = Field(min_length=12, max_length=128)


class RotateSecretResponse(DTO):
    circle_id: UUID
    invite_generation: int
    version: Version
    cancelled_requests: int
