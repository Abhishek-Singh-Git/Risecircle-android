"""Wire DTOs for S46 private proof upload authorization."""

from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

MediaKind = Literal["image", "video"]
MediaMime = Literal["image/jpeg", "image/png", "video/mp4"]
IntentState = Literal[
    "pending_upload",
    "confirming",
    "confirmed",
    "validating",
    "ready",
    "rejected",
    "expired",
    "deleted",
]


class UploadIntentRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: MediaMime
    bytes: int = Field(ge=1, le=26_214_400)
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")


class UploadIntentResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    intent_id: UUID
    url: str
    required_headers: dict[str, str]
    expires_at: datetime


class UploadConfirmResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    intent_id: UUID
    state: IntentState


class UploadStatusResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    intent_id: UUID
    attempt_id: UUID
    kind: MediaMime
    state: IntentState
    rejection_reason: str | None = None
    expires_at: datetime
    asset_id: UUID | None = Field(
        default=None,
        description="Validated asset available for this owner and attempt. Rechecked on submit.",
    )
