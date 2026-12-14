"""Durable daily boundary catch-up and scheduled zone-transition job handler."""

from __future__ import annotations

import asyncio

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db.runtime import Database
from app.core.outbox.events import Event


async def boundary_effect(session: AsyncSession, event: Event) -> None:
    """Process due boundaries atomically inside the handler transaction."""
    del event
    await session.execute(text("SELECT profile.process_due_boundaries(100)"))
    await session.execute(text("SELECT goals.materialize_active_owners_today(100)"))


async def process_due_boundaries_tick(db: Database) -> int:
    """Periodic worker tick to catch up missed daily boundaries."""
    async with asyncio.timeout(5), db.transaction() as session:
        count = await session.scalar(text("SELECT profile.process_due_boundaries(100)"))
        await session.execute(text("SELECT goals.materialize_active_owners_today(100)"))
        return int(count or 0)
