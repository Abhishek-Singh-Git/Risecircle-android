"""Wire DTOs for S49 one-time proof viewing."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class ViewGrantResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    grant_id: UUID
    path: str
    expires_at: datetime
