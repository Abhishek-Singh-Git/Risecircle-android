"""Wire DTOs for S57 daily score breakdown."""

from __future__ import annotations

from datetime import date
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class DailyScoreView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    date: date
    circle_id: UUID
    wins: int
    win_points: int
    usage_available: bool
    usage_points: int | None = None
    total: int
    version: int
    provisional: bool
