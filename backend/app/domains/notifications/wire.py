"""Wire DTOs for authorized inbox and category notification preferences."""

from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from app.core.http.wire import DTO

Category = Literal["membership", "support", "challenges", "chat", "rituals"]


class InboxItemView(DTO):
    id: UUID
    event_id: UUID | None = None
    category: Category
    target_kind: str
    target_id: UUID
    summary: str
    created_at: datetime
    expires_at: datetime
    read_at: datetime | None


class InboxListResponse(DTO):
    items: list[InboxItemView]
    next_cursor: str | None
    server_time: datetime


class NotificationPrefItem(DTO):
    category: Category
    push_enabled: bool
    quiet_hours_enabled: bool


class NotificationPrefsResponse(DTO):
    items: list[NotificationPrefItem]
    server_time: datetime


class NotificationPrefUpdateRequest(DTO):
    items: list[NotificationPrefItem]
