"""Outbox handler for S56 credit rebuild."""

from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.outbox.events import Event


async def credit_rebuild_effect(_session: AsyncSession, _event: Event) -> None:
    return None
