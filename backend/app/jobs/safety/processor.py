"""Idempotent worker effects for safety blocks and report escalation."""

from __future__ import annotations

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.outbox.events import Event


async def safety_block_effect(session: AsyncSession, event: Event) -> None:
    """Record durable processing of a relationship block event."""
    await session.execute(text("SELECT 1"))


async def safety_report_effect(session: AsyncSession, event: Event) -> None:
    """Escalate overdue open safety reports past their 24h deadline."""
    await session.execute(
        text("SELECT safety.escalate_if_overdue(:p_report_id)"),
        {"p_report_id": event.resource_id},
    )
