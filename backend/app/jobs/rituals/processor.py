"""S62 durable job handler for ritual exit cancellation and due window cleanup."""

from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.outbox.events import Event
from app.domains.rituals.service import cancel_rituals_on_member_exit


async def rituals_sync_effect(session: AsyncSession, event: Event) -> None:
    await cancel_rituals_on_member_exit(
        session,
        circle_id=event.stream,
        principal_id=event.resource_id,
        now=event.occurred_at,
    )
