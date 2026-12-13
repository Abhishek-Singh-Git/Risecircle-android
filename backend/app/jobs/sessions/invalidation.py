"""Outbox worker handler for session.invalidated events."""

from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.outbox.events import Event
from app.domains.sessions.events import dispatch_session_invalidation


async def session_invalidation_effect(session: AsyncSession, event: Event) -> None:
    """No-op guarded effect; handler_receipts records completion atomically."""
    del session, event


async def session_invalidation_deliver(event: Event) -> None:
    """Notify registered channel handlers after transaction commit."""
    await dispatch_session_invalidation(
        principal_id=event.resource_id,
        session_id=event.stream,
        reason="revoked",
    )
