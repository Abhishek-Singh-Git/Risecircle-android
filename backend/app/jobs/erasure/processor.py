"""S64 durable outbox handler for account erasure cascade."""

from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.outbox.events import Event
from app.domains.erasure.service import execute_erasure_cascade


async def erasure_cascade_effect(session: AsyncSession, event: Event) -> None:
    await execute_erasure_cascade(session, request_id=event.resource_id, now=event.occurred_at)
