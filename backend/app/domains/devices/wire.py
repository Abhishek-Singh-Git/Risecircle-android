"""Wire DTOs for device installation registration."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class DeviceBindRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    token: str = Field(min_length=16, max_length=4096)
    platform: Literal["android"] = "android"


class DeviceBindingResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    installation_id: str
    platform: Literal["android"]
    binding_generation: int
    updated_at: datetime
