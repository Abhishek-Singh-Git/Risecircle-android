"""Wire DTOs for contact safety, reporting, and person blocking."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import Field, field_validator

from app.core.http.wire import DTO


class ReportCreateRequest(DTO):
    kind: str = Field(min_length=2, max_length=32, pattern=r"^[a-z][a-z0-9_]{1,31}$")
    target_id: str = Field(
        min_length=36,
        max_length=36,
        pattern=r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$",
    )
    reason: str = Field(min_length=1, max_length=500)

    @field_validator("reason")
    @classmethod
    def _strip_reason(cls, value: str) -> str:
        trimmed = value.strip()
        if not trimmed:
            raise ValueError("reason must not be blank")
        return trimmed


class ReportAcceptedResponse(DTO):
    report_id: UUID
    status: str
    escalation_due_at: datetime


class BlockStateResponse(DTO):
    blocked_principal_id: UUID
    active: bool
    updated_at: datetime


class BlockedPrincipalItem(DTO):
    blocked_principal_id: UUID
    updated_at: datetime


class BlockedListResponse(DTO):
    items: list[BlockedPrincipalItem]
    next_cursor: str | None
    server_time: datetime
