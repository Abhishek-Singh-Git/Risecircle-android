"""Wire DTOs for GET /v1/sync."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict

StreamType = Literal["user", "circle"]


class StreamChangeView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    seq: int
    event_id: UUID
    kind: str
    resource_id: UUID
    payload: dict[str, Any]
    created_at: datetime


class SyncResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    stream: str
    head_seq: int
    snapshot_required: bool
    changes: list[StreamChangeView]
    next_cursor: int
