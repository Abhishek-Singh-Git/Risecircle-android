"""S63 durable retention sweep job handler."""

from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.lifecycle.retention import run_retention_sweep
from app.core.outbox.events import Event


async def retention_sweep_effect(session: AsyncSession, event: Event) -> None:
    await run_retention_sweep(session, kind="all", now=event.occurred_at)
