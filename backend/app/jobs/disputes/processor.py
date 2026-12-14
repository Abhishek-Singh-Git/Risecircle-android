"""Outbox handler for S53 dispute escalation."""

from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.outbox.events import Event


async def dispute_escalate_effect(_session: AsyncSession, _event: Event) -> None:
    return None
