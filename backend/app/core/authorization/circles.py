"""Live circle membership and leadership authorization helpers."""

from __future__ import annotations

from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession


async def require_active_member(
    session: AsyncSession,
    circle_id: UUID,
    actor_id: UUID,
) -> str:
    """Verify live membership in an active circle; returns role ('leader' or 'member')."""
    row = (
        await session.execute(
            text("SELECT role FROM circles.get_circle_for_member(:p_cid, :p_actor)"),
            {"p_cid": circle_id, "p_actor": actor_id},
        )
    ).first()
    if row is None:
        raise HTTPException(404)
    return str(row.role)


async def require_leader(
    session: AsyncSession,
    circle_id: UUID,
    actor_id: UUID,
) -> None:
    """Verify the actor is the current live leader of an active circle."""
    role = await require_active_member(session, circle_id, actor_id)
    if role != "leader":
        raise HTTPException(403)
