"""Reusable contact-safety policy helpers enforcing D06 bidirectional block rules."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession


async def is_blocked(session: AsyncSession, a: UUID, b: UUID) -> bool:
    """Return True if either party has an active block against the other."""
    if a == b:
        return False
    result = (
        await session.execute(
            text("SELECT safety.is_blocked(:p_a, :p_b)"),
            {"p_a": a, "p_b": b},
        )
    ).scalar_one()
    return bool(result)


async def require_unblocked_interaction(session: AsyncSession, a: UUID, b: UUID) -> None:
    """Deny direct interactions, support, notifications, and peer reviews when blocked."""
    if await is_blocked(session, a, b):
        raise PermissionError("contact_blocked")
