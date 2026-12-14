"""Idempotent worker handler for S39 timeout lease expiry."""

from __future__ import annotations

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.outbox.events import Event


async def timeout_expiry_effect(session: AsyncSession, event: Event) -> None:
    """Expire elapsed active timeout leases."""
    _ = event
    await session.execute(
        text(
            "UPDATE timeouts.timeout_leases "
            "SET status = 'expired', ended_at = COALESCE(ended_at, expires_at) "
            "WHERE status = 'active' AND expires_at <= clock_timestamp()"
        )
    )
