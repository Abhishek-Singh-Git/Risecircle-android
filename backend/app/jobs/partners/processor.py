"""Outbox worker for daily partner assignment and withdrawal recalculation."""

from __future__ import annotations

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.outbox.events import Event


async def partner_rotation_effect(session: AsyncSession, event: Event) -> None:
    if event.kind == "circles.membership.revoked":
        await session.execute(
            text("SELECT partners.withdraw_member(:p_circle, :p_user)"),
            {"p_circle": event.stream, "p_user": event.resource_id},
        )
    elif event.kind == "circles.disbanded":
        await session.execute(
            text("SELECT partners.withdraw_circle(:p_circle)"),
            {"p_circle": event.stream},
        )
