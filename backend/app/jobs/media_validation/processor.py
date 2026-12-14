"""Media validation outbox effect (S47)."""

from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.outbox.events import Event


async def media_validation_effect(_session: AsyncSession, _event: Event) -> None:
    return None
