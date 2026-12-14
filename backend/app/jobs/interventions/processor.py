"""Idempotent worker handler for S38 evaluated intervention stage events."""

from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.outbox.events import Event


async def intervention_stage_effect(session: AsyncSession, event: Event) -> None:
    """Record/audit evaluated intervention stage outbox event."""
    _ = (session, event)
