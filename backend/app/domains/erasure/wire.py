"""Wire DTOs for S64 account deletion preflight, request, and opaque receipt."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class OwnedCircleBlockerView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    circle_id: UUID
    name: str
    member_count: int


class DeletionImpactView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    can_delete: bool
    owned_circles: list[OwnedCircleBlockerView]


class DeletionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    password: str = Field(min_length=1, max_length=256)


class DeletionReceiptView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    request_id: UUID
    receipt_token: str | None = None
    status: str
    completed_at: datetime | None = None
    expires_at: datetime
