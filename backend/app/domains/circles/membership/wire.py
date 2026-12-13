"""Wire DTOs for circle roster, decisions, removal, transfer, and disband."""

from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import Field

from app.core.http.wire import DTO, Version


class MemberView(DTO):
    principal_id: UUID
    display_name: str
    role: str
    joined_at: datetime


class MemberListResponse(DTO):
    items: list[MemberView]
    next_cursor: str | None
    server_time: datetime


class CircleJoinRequestItem(DTO):
    id: UUID
    requester_id: UUID
    display_name: str
    status: str
    invite_generation: int
    expires_at: datetime
    created_at: datetime


class CircleJoinRequestListResponse(DTO):
    items: list[CircleJoinRequestItem]
    next_cursor: str | None
    server_time: datetime


class JoinDecisionRequest(DTO):
    decision: Literal["accept", "reject"]


class JoinDecisionResponse(DTO):
    request_id: UUID
    circle_id: UUID
    status: str
    version: Version


class RemoveMemberRequest(DTO):
    member_id: str = Field(
        min_length=36,
        max_length=36,
        pattern=r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$",
    )


class TransferOfferRequest(DTO):
    successor_id: str = Field(
        min_length=36,
        max_length=36,
        pattern=r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$",
    )


class TransferOfferView(DTO):
    id: UUID
    circle_id: UUID
    from_leader_id: UUID
    successor_id: UUID
    status: str
    expires_at: datetime
    created_at: datetime


class TransferListResponse(DTO):
    items: list[TransferOfferView]
    next_cursor: str | None
    server_time: datetime


class MembershipMutationResponse(DTO):
    circle_id: UUID
    status: str
    version: Version
