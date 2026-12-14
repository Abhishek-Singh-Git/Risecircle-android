"""Wire DTOs for circle chat messages and reactions."""

from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

ReactionKind = Literal["heart", "clap", "thumbs_up"]


class MessageCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: str = Field(min_length=1, max_length=2000)
    client_uuid: UUID


class ReactionPutRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: ReactionKind


class ReactionCounts(BaseModel):
    model_config = ConfigDict(extra="forbid")

    heart: int = 0
    clap: int = 0
    thumbs_up: int = 0


class MessageAuthorView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: UUID
    display_name: str


class MessageView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: UUID
    circle_id: UUID
    sender: MessageAuthorView
    text: str
    version: int
    reactions: ReactionCounts
    my_reaction: ReactionKind | None = None
    created_at: datetime


class MessageListResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[MessageView]
    next_cursor: str | None = None


class ReactionSummaryResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    message_id: UUID
    version: int
    reactions: ReactionCounts
    my_reaction: ReactionKind | None = None
