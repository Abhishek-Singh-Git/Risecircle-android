"""Revoke live consent contracts on membership exit/removal or relationship block."""

from __future__ import annotations

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.outbox.events import Event


async def consent_revocation_effect(session: AsyncSession, event: Event) -> None:
    if event.kind == "circles.membership.revoked":
        await session.execute(
            text("SELECT consent.revoke_for_member(:p_circle, :p_user)"),
            {"p_circle": event.stream, "p_user": event.resource_id},
        )
    elif event.kind == "circles.disbanded":
        await session.execute(
            text("SELECT consent.revoke_for_circle(:p_circle)"),
            {"p_circle": event.stream},
        )
    elif event.kind == "safety.relationship.blocked":
        await session.execute(
            text("SELECT consent.revoke_for_pair(:p_a, :p_b)"),
            {"p_a": event.stream, "p_b": event.resource_id},
        )
