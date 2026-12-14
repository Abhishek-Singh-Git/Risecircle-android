"""Wire DTOs for S51 human review verdicts and settled results."""

from __future__ import annotations

from datetime import date, datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

ResultOutcome = Literal["passed", "unreviewed_pass", "failed", "voided"]
ResultSource = Literal[
    "human_review", "review_timeout", "log_rule", "system_void", "appeal_reversal"
]


class ReviewVoteRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    verdict: Literal["pass", "fail"]
    expected_version: int = Field(ge=1)


class AttemptResultView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    attempt_id: UUID
    outcome: ResultOutcome
    reason: str
    source: ResultSource
    revision: int
    qualification_date: date | None = None
    resolved_at: datetime
