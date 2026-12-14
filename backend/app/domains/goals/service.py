"""Private goal CRUD and daily instance materialization services."""

from __future__ import annotations

from uuid import UUID, uuid4

from fastapi import HTTPException
from sqlalchemy import text

from app.core.db.runtime import Database
from app.core.security.context import Actor, scoped
from app.domains.goals.wire import (
    GoalCreateRequest,
    GoalInstanceView,
    GoalListResponse,
    GoalUpdateRequest,
    GoalView,
    TodayResponse,
)


def _to_goal_view(row: object) -> GoalView:
    return GoalView(
        id=row.id,  # type: ignore[attr-defined]
        title=str(row.title),  # type: ignore[attr-defined]
        target=int(row.daily_target),  # type: ignore[attr-defined]
        next_day_target=(
            int(row.next_day_target) if row.next_day_target is not None else None  # type: ignore[attr-defined]
        ),
        unit=str(row.unit),  # type: ignore[attr-defined,arg-type]
        version=int(row.version),  # type: ignore[attr-defined]
        created_local_date=row.created_local_date,  # type: ignore[attr-defined]
        created_at=row.created_at,  # type: ignore[attr-defined]
        updated_at=row.updated_at,  # type: ignore[attr-defined]
    )


async def create_goal(
    db: Database,
    *,
    actor: Actor,
    payload: GoalCreateRequest,
) -> GoalView:
    trimmed = payload.title.strip()
    if not trimmed or len(trimmed) > 100:
        raise HTTPException(422)
    goal_id = uuid4()
    async with scoped(db, actor, "goals.create", goal_id) as session:
        row = (
            await session.execute(
                text(
                    "SELECT id, title, daily_target, next_day_target, unit, version, "
                    "created_local_date, created_at, updated_at "
                    "FROM goals.create_goal(:p_id, :p_owner, :p_title, :p_target, :p_unit)"
                ),
                {
                    "p_id": goal_id,
                    "p_owner": actor.subject,
                    "p_title": trimmed,
                    "p_target": payload.target,
                    "p_unit": payload.unit,
                },
            )
        ).one()
    return _to_goal_view(row)


async def list_goals(db: Database, *, actor: Actor) -> GoalListResponse:
    async with scoped(db, actor, "goals.list", actor.subject) as session:
        rows = (
            await session.execute(
                text(
                    "SELECT id, title, daily_target, next_day_target, unit, version, "
                    "created_local_date, created_at, updated_at "
                    "FROM goals.list_goals(:p_owner)"
                ),
                {"p_owner": actor.subject},
            )
        ).all()
    return GoalListResponse(items=[_to_goal_view(r) for r in rows])


async def get_goal(db: Database, *, actor: Actor, goal_id: UUID) -> GoalView:
    async with scoped(db, actor, "goals.read", goal_id) as session:
        row = (
            await session.execute(
                text(
                    "SELECT id, title, daily_target, next_day_target, unit, version, "
                    "created_local_date, created_at, updated_at "
                    "FROM goals.get_goal(:p_id, :p_owner)"
                ),
                {"p_id": goal_id, "p_owner": actor.subject},
            )
        ).first()
    if row is None:
        raise HTTPException(404)
    return _to_goal_view(row)


async def update_goal(
    db: Database,
    *,
    actor: Actor,
    goal_id: UUID,
    payload: GoalUpdateRequest,
) -> GoalView:
    trimmed: str | None = None
    if payload.title is not None:
        trimmed = payload.title.strip()
        if not trimmed or len(trimmed) > 100:
            raise HTTPException(422)
    if trimmed is None and payload.target is None:
        raise HTTPException(422)
    async with scoped(db, actor, "goals.update", goal_id) as session:
        row = (
            await session.execute(
                text(
                    "SELECT outcome, id, title, daily_target, next_day_target, unit, version, "
                    "created_local_date, created_at, updated_at "
                    "FROM goals.update_goal(:p_id, :p_owner, :p_title, :p_target, :p_version)"
                ),
                {
                    "p_id": goal_id,
                    "p_owner": actor.subject,
                    "p_title": trimmed,
                    "p_target": payload.target,
                    "p_version": payload.version,
                },
            )
        ).one()
    if row.outcome == "not_found":
        raise HTTPException(404)
    if row.outcome == "conflict":
        raise HTTPException(409)
    return _to_goal_view(row)


async def delete_goal(db: Database, *, actor: Actor, goal_id: UUID) -> None:
    async with scoped(db, actor, "goals.delete", goal_id) as session:
        deleted = (
            await session.execute(
                text("SELECT goals.delete_goal(:p_id, :p_owner)"),
                {"p_id": goal_id, "p_owner": actor.subject},
            )
        ).scalar_one()
    if not bool(deleted):
        raise HTTPException(404)


async def get_today(db: Database, *, actor: Actor) -> TodayResponse:
    async with scoped(db, actor, "goals.today", actor.subject) as session:
        today_date = (
            await session.execute(
                text("SELECT goals.local_today(:p_owner)"),
                {"p_owner": actor.subject},
            )
        ).scalar_one()
        rows = (
            await session.execute(
                text(
                    "SELECT id, goal_id, title, local_date, target_snapshot, "
                    "unit_snapshot, logged_total, kept "
                    "FROM goals.get_today(:p_owner)"
                ),
                {"p_owner": actor.subject},
            )
        ).all()
    instances = [
        GoalInstanceView(
            id=r.id,
            goal_id=r.goal_id,
            title=str(r.title),
            local_date=r.local_date,
            target_snapshot=int(r.target_snapshot),
            unit=str(r.unit_snapshot),  # type: ignore[arg-type]
            logged_total=int(r.logged_total),
            kept=bool(r.kept),
        )
        for r in rows
    ]
    return TodayResponse(local_date=today_date, instances=instances)
