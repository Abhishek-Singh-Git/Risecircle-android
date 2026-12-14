"""Outbox handler for S57 daily score updates."""

from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.outbox.events import Event


async def daily_scores_effect(_session: AsyncSession, _event: Event) -> None:
    return None
