"""Outbox handler for S58 weekly standings close."""

from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.outbox.events import Event


async def week_close_effect(_session: AsyncSession, _event: Event) -> None:
    return None
