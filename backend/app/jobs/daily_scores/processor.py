"""Outbox handler for S57 daily score total reconciliation."""

from __future__ import annotations

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.outbox.events import Event


async def daily_scores_effect(session: AsyncSession, event: Event) -> None:
    """Reconcile drifted total_points without fabricating missing usage observations."""
    await session.execute(text("SELECT set_config('rise.scope', 'worker:competition', true)"))
    await session.execute(
        text(
            "UPDATE competition.member_days "
            "SET total_points = LEAST(60, win_points + COALESCE(usage_points, 0)), "
            "    updated_at = :now "
            "WHERE (id = :rid OR circle_id = :rid OR principal_id = :rid) "
            "  AND total_points <> LEAST(60, win_points + COALESCE(usage_points, 0))"
        ),
        {"rid": event.resource_id, "now": event.occurred_at},
    )
