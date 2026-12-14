"""Wire DTOs for S48 proof submission and review clock."""

from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class SubmitProofRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    asset_id: UUID


class SubmitProofResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    submission_id: UUID
    attempt_id: UUID
    state: Literal["waiting_review"]
    version: int
    submitted_at: datetime
    review_due_at: datetime
