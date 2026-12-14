"""S59 durable job handler for locking weekly pair and team rosters."""

from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.outbox.events import Event
from app.domains.competition.teams.service import lock_week_rosters, monday_for


async def rosters_lock_effect(session: AsyncSession, event: Event) -> None:
    ws = monday_for(event.occurred_at.date())
    await lock_week_rosters(session, circle_id=event.stream, week_start=ws)
