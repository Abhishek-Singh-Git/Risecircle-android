"""Wire DTOs for S44 challenges and participation transitions."""

from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

ChallengeMode = Literal["log_rule", "manual_proof"]
AttemptState = Literal[
    "invited",
    "accepted",
    "declined",
    "submitted",
    "waiting_review",
    "passed",
    "unreviewed_pass",
    "failed",
    "expired",
    "voided",
]


class LogRuleSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    required_unit: str = Field(min_length=1, max_length=32)
    target_amount: int = Field(ge=1, le=10000)


class ChallengeCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    conditions: str = Field(min_length=1, max_length=500)
    stakes: str | None = Field(default=None, max_length=140)
    deadline: datetime
    participant_ids: list[UUID] = Field(min_length=1, max_length=20)
    mode: ChallengeMode
    log_rule: LogRuleSpec | None = None


class AttemptDecisionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    choice: Literal["accept", "decline"]
    goal_id: UUID | None = None


class AttemptView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    attempt_id: UUID
    challenge_id: UUID
    circle_id: UUID
    participant_id: UUID
    reviewer_id: UUID
    mode: ChallengeMode
    required_unit: str | None = Field(default=None, min_length=1, max_length=32)
    target_amount: int | None = Field(default=None, ge=1, le=10000)
    state: AttemptState
    version: int
    conditions: str
    stakes: str | None = None
    deadline: datetime
    decided_at: datetime | None = None
    # Private goal binding is ONLY visible to the participant, never to the reviewer.
    bound_goal_id: UUID | None = None


class ChallengeView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    challenge_id: UUID
    circle_id: UUID
    creator_id: UUID
    conditions: str
    stakes: str | None = None
    deadline: datetime
    mode: ChallengeMode
    attempts: list[AttemptView]


class ChallengeListResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    challenges: list[ChallengeView]
