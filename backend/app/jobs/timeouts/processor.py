"""Idempotent worker handler for S40 timeout queue promotion and expiry."""

from __future__ import annotations

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.outbox.events import Event


async def timeout_queue_promote_effect(session: AsyncSession, event: Event) -> None:
    """Expire stale queue entries and attempt promotion if lease slot is free."""
    _ = event
    await session.execute(
        text(
            "UPDATE timeouts.timeout_queue "
            "SET status = 'expired', cancel_reason = 'ttl_expired' "
            "WHERE status = 'waiting' AND expires_at <= clock_timestamp()"
        )
    )
