"""Outbox handler and periodic runner for S58 weekly standings close."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db.runtime import Database
from app.core.outbox.events import Event
from app.domains.competition.weeks.service import recompute_week_standings


async def close_due_weeks_tx(
    session: AsyncSession,
    *,
    target_id: UUID | None = None,
    now: datetime | None = None,
    limit: int = 100,
) -> int:
    """Finalize open competition weeks whose 7-day window has completed."""
    ts = now or datetime.now(UTC)
    cutoff_week_start = ts.date() - timedelta(days=7)
    await session.execute(text("SELECT set_config('rise.scope', 'worker:competition', true)"))
    if target_id is not None:
        rows = (
            await session.execute(
                text(
                    "SELECT id, circle_id, week_start FROM competition.competition_weeks "
                    "WHERE closed_at IS NULL AND week_start <= :cutoff "
                    "  AND (circle_id = :tid OR id = :tid) "
                    "ORDER BY week_start ASC LIMIT :lim"
                ),
                {"cutoff": cutoff_week_start, "tid": target_id, "lim": limit},
            )
        ).all()
    else:
        rows = (
            await session.execute(
                text(
                    "SELECT id, circle_id, week_start FROM competition.competition_weeks "
                    "WHERE closed_at IS NULL AND week_start <= :cutoff "
                    "ORDER BY week_start ASC LIMIT :lim"
                ),
                {"cutoff": cutoff_week_start, "lim": limit},
            )
        ).all()
    closed = 0
    for row in rows:
        await recompute_week_standings(
            session,
            circle_id=UUID(str(row.circle_id)),
            week_start=row.week_start,
            provisional=False,
            as_of=ts,
        )
        closed += 1
    return closed


async def week_close_effect(session: AsyncSession, event: Event) -> None:
    await close_due_weeks_tx(session, target_id=event.resource_id, now=event.occurred_at)


async def close_due_weeks(db: Database, *, now: datetime | None = None) -> int:
    async with db.transaction() as session:
        return await close_due_weeks_tx(session, now=now)
