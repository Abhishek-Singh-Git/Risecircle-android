"""Wire DTOs for isolated S36 usage ingestion and scoped peer projections."""

from __future__ import annotations

from datetime import date, datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

UsageCoverageWire = Literal["COMPLETE", "PARTIAL", "UNKNOWN", "DENIED"]
PeerProjectionState = Literal["available", "unavailable", "hidden", "stale"]


class AllowedAppDetailIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    app_package: str = Field(min_length=1, max_length=255)
    observed_seconds: int = Field(ge=0, le=86400)
    last_used_at: datetime | None = None


class UsageDayPutIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    generation: str = Field(min_length=1, max_length=128)
    revision: int = Field(ge=1)
    observed_seconds: int | None = Field(default=None, ge=0, le=86400)
    coverage: UsageCoverageWire
    as_of: datetime
    has_anomaly: bool = False
    last_foreground_at: datetime | None = None
    last_keyguard_hidden_at: datetime | None = None
    last_screen_interactive_at: datetime | None = None
    allowed_details: list[AllowedAppDetailIn] = Field(default_factory=list, max_length=100)


class UsageDayIngestOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    usage_day_id: UUID
    local_date: date
    revision: int
    effective_coverage: UsageCoverageWire
    is_complete_for_ranking: bool
    is_self_reported: bool = True


class PeerAppUsageProjection(BaseModel):
    model_config = ConfigDict(extra="forbid")

    app_package: str
    observed_seconds: int | None = None
    last_used_at: datetime | None = None


class PeerUsageSummaryOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    contract_id: UUID
    local_date: date
    state: PeerProjectionState
    total_observed_seconds: int | None = None
    totals_include_hidden_disclosure: bool = False
    coverage: UsageCoverageWire | None = None
    as_of: datetime | None = None
    last_used_at: datetime | None = None
    last_keyguard_hidden_at: datetime | None = None
    last_screen_interactive_at: datetime | None = None
    apps: list[PeerAppUsageProjection] = Field(default_factory=list)
