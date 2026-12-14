"""Wire DTOs for S53 disputes and written statements."""

from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

DisputeStatus = Literal["open", "assigned", "upheld", "reversed", "insufficient"]


class DisputeOpenRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    statement: str = Field(min_length=1, max_length=1000)


class DisputeStatementRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    statement: str = Field(min_length=1, max_length=1000)


class DisputeStatementView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    party_id: UUID
    role: Literal["appellant", "respondent"]
    body: str
    updated_at: datetime


class DisputeView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    case_id: UUID
    attempt_id: UUID
    initial_outcome: Literal["passed", "unreviewed_pass", "failed"]
    status: DisputeStatus
    provisional: bool
    version: int
    statement_due_at: datetime
    review_target_at: datetime
    opened_at: datetime
    closed_at: datetime | None = None
    resulting_outcome: str | None = None
    decision_rationale: str | None = None
    statements: list[DisputeStatementView]
