"""Streak reconciliation and kept-day history query service."""

from __future__ import annotations

from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import text

from app.core.db.runtime import Database
from app.core.security.context import Actor, scoped
from app.domains.goals.streaks.wire import GoalDayHistoryItem, GoalHistoryResponse


async def get_goal_history(
    db: Database,
    *,
    actor: Actor,
    goal_id: UUID,
    limit: int = 30,
) -> GoalHistoryResponse:
    bounded = max(1, min(limit, 90))
    async with scoped(db, actor, "goals.history.read", goal_id) as session:
        summary = (
            await session.execute(
                text(
                    "SELECT found, current_streak, projection_version "
                    "FROM goals.reconcile_and_get_streak(:p_goal, :p_owner)"
                ),
                {"p_goal": goal_id, "p_owner": actor.subject},
            )
        ).one()
        if not bool(summary.found):
            raise HTTPException(404)
        rows = (
            await session.execute(
                text(
                    "SELECT local_date, kept, logged_total, target_snapshot, closed "
                    "FROM goals.list_history(:p_goal, :p_owner, :p_limit)"
                ),
                {"p_goal": goal_id, "p_owner": actor.subject, "p_limit": bounded},
            )
        ).all()

    return GoalHistoryResponse(
        goal_id=goal_id,
        current_streak=int(summary.current_streak),
        projection_version=int(summary.projection_version),
        items=[
            GoalDayHistoryItem(
                local_date=r.local_date,
                kept=bool(r.kept),
                amount=int(r.logged_total),
                target=int(r.target_snapshot),
                closed=bool(r.closed),
            )
            for r in rows
        ],
        next_cursor=None,
    )
