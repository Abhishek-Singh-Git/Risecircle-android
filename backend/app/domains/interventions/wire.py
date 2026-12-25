"""Wire DTOs for S38 intervention rules, episode dismissal, and snapshot evaluation."""

from __future__ import annotations

from datetime import date, datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class InterventionRuleItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    app_package: str = Field(min_length=3, max_length=160)
    daily_budget_minutes: int = Field(ge=5, le=480)
    enabled: bool = True


class InterventionRulesPutRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    rules: list[InterventionRuleItem] = Field(max_length=100)


class InterventionRulesResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    rules: list[InterventionRuleItem]


class EpisodeDismissResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    episode_id: UUID
    dismissed_at: datetime


class EpisodeView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    episode_id: UUID
    app_package: str
    local_date: date
    highest_stage: int
    last_revision: int
    dismissed_at: datetime | None = None
    last_effect_at: datetime | None = None
    created_at: datetime


class EpisodeListResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[EpisodeView]


class EvaluateSnapshotIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    doer_id: UUID
    circle_id: UUID | None = None
    contract_id: UUID | None = None
    helper_id: UUID | None = None
    app_package: str = Field(min_length=3, max_length=160)
    local_date: date
    revision: int = Field(ge=1)
    observed_minutes: int = Field(ge=0, le=1440)
    coverage: Literal["COMPLETE", "PARTIAL", "UNKNOWN", "DENIED"]
    as_of: datetime
    is_synthetic_test: bool = True


class StageEffectOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    stage: int
    effect_kind: str
    status: str
    effect_id: UUID


class EvaluateSnapshotOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    episode_id: UUID | None = None
    highest_stage: int = 0
    dismissed: bool = False
    effects: list[StageEffectOut] = Field(default_factory=list)
