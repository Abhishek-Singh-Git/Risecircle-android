"""Idempotent worker handler for authorized inbox materialization."""

from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.outbox.events import Event
from app.domains.notifications.registry import dispatch_event_to_inbox


async def notification_delivery_effect(session: AsyncSession, event: Event) -> None:
    await dispatch_event_to_inbox(session, event)
