"""Wire DTOs for versioned accountability contracts and hidden apps."""

from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

ConsentScope = Literal[
    "total",
    "named_app",
    "last_used",
    "unlock_indicator",
    "active_indicator",
    "reminder",
    "nudge",
    "partner_alert",
    "timeout",
]

ALL_CONSENT_SCOPES: tuple[ConsentScope, ...] = (
    "total",
    "named_app",
    "last_used",
    "unlock_indicator",
    "active_indicator",
    "reminder",
    "nudge",
    "partner_alert",
    "timeout",
)


class TimeoutConditions(BaseModel):
    model_config = ConfigDict(extra="forbid")

    app_package: str = Field(min_length=3, max_length=160, pattern=r"^[a-zA-Z0-9._-]+$")
    max_minutes: int = Field(ge=1, le=240)
    daily_cap: int = Field(ge=1, le=10)


class ContractCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    helper_id: UUID
    scopes: list[ConsentScope] = Field(min_length=1, max_length=9)
    conditions: TimeoutConditions | None = None
    expires_at: datetime


class ContractDecisionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: int = Field(ge=1)


class ContractReplaceRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: int = Field(ge=1)
    scopes: list[ConsentScope] = Field(min_length=1, max_length=9)
    conditions: TimeoutConditions | None = None
    expires_at: datetime


class ContractView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: UUID
    circle_id: UUID
    doer_id: UUID
    helper_id: UUID
    version: int
    state: str
    scopes: dict[ConsentScope, bool]
    conditions: TimeoutConditions | None = None
    expires_at: datetime
    created_at: datetime
    updated_at: datetime


class ContractListResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[ContractView]


class HiddenAppsPutRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    packages: list[str] = Field(max_length=200)


class HiddenAppsResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    packages: list[str]
