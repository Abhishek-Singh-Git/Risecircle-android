"""Review deadline outbox handler (S48)."""

from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.outbox.events import Event


async def review_due_effect(_session: AsyncSession, _event: Event) -> None:
    return None
