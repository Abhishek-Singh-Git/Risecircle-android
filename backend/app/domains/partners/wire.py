"""Wire DTOs for partner availability and assignments."""

from __future__ import annotations

from datetime import date, datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class AvailabilityPutRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    circle_id: UUID
    date: date
    available: bool


class AvailabilityResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    circle_id: UUID
    local_date: date
    available: bool


class AvailabilityListResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[AvailabilityResponse]


class PartnerAssignmentView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: UUID
    circle_id: UUID
    doer_id: UUID
    helper_id: UUID
    local_date: date
    contract_id: UUID
    contract_version: int
    state: str
    expires_at: datetime


class AssignmentListResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[PartnerAssignmentView]
