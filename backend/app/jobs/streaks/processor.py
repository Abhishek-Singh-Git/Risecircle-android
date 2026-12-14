"""Idempotent worker handler for goal streak and kept-day reconciliation."""

from __future__ import annotations

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.outbox.events import Event


async def streak_reconcile_effect(session: AsyncSession, event: Event) -> None:
    """Reconcile goal_days and streak_state under goal lock."""
    await session.execute(
        text("SELECT goals.reconcile_goal_by_log(:p_log)"),
        {"p_log": event.resource_id},
    )
