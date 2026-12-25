"""Outbox handler for S56 credit rebuild."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.outbox.events import Event
from app.domains.competition.credits.service import reconcile_day


async def credit_rebuild_effect(session: AsyncSession, event: Event) -> None:
    """Idempotently rebuild top-3 wins, XP, and badges for a qualifying attempt's day."""
    await session.execute(text("SELECT set_config('rise.scope', 'worker:challenges', true)"))
    row = (
        await session.execute(
            text(
                "SELECT a.circle_id, a.participant_id, r.qualification_date "
                "FROM challenges.challenge_attempts a "
                "JOIN challenges.attempt_results r ON r.attempt_id = a.id "
                "WHERE a.id = :aid"
            ),
            {"aid": event.resource_id},
        )
    ).first()
    if row is None or row.qualification_date is None:
        return
    await reconcile_day(
        session,
        member_id=UUID(str(row.participant_id)),
        circle_id=UUID(str(row.circle_id)),
        local_date=row.qualification_date,
        cause_id=event.event_id,
    )
