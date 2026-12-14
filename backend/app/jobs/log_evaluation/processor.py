"""Outbox effect for S52 log-based challenge evaluation."""

from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.outbox.events import Event


async def log_evaluation_effect(_session: AsyncSession, _event: Event) -> None:
    return None
