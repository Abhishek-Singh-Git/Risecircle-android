"""Atomic activity log create/edit/delete and feed services."""

from __future__ import annotations

from datetime import UTC, date, datetime
from uuid import UUID, uuid4

from fastapi import HTTPException
from sqlalchemy import text

from app.core.db.runtime import Database
from app.core.outbox.events import Event, enqueue
from app.core.security.context import Actor, scoped
from app.domains.activity.wire import (
    ActivityLogCreateRequest,
    ActivityLogPatchRequest,
    ActivityLogView,
    FeedItemView,
    FeedResponse,
)
from app.domains.goals.progress.registry import run_credit_reconciliation


def _to_log_view(row: object) -> ActivityLogView:
    return ActivityLogView(
        id=row.id,  # type: ignore[attr-defined]
        goal_id=row.goal_id,  # type: ignore[attr-defined]
        instance_id=row.instance_id,  # type: ignore[attr-defined]
        client_uuid=row.client_uuid,  # type: ignore[attr-defined]
        local_date=row.local_date,  # type: ignore[attr-defined]
        amount=int(row.amount),  # type: ignore[attr-defined]
        version=int(row.version),  # type: ignore[attr-defined]
        logged_at=row.logged_at,  # type: ignore[attr-defined]
        updated_at=row.updated_at,  # type: ignore[attr-defined]
        instance_logged_total=int(row.instance_logged_total),  # type: ignore[attr-defined]
        instance_kept=bool(row.instance_kept),  # type: ignore[attr-defined]
    )


async def create_log(
    db: Database,
    *,
    actor: Actor,
    goal_id: UUID,
    payload: ActivityLogCreateRequest,
) -> ActivityLogView:
    log_id = uuid4()
    async with scoped(db, actor, "activity.log.create", log_id) as session:
        row = (
            await session.execute(
                text(
                    "SELECT outcome, id, goal_id, instance_id, client_uuid, local_date, "
                    "amount, version, logged_at, updated_at, instance_logged_total, instance_kept "
                    "FROM activity.create_log("
                    ":p_id, :p_owner, :p_goal, :p_client_uuid, :p_amount, :p_date)"
                ),
                {
                    "p_id": log_id,
                    "p_owner": actor.subject,
                    "p_goal": goal_id,
                    "p_client_uuid": payload.client_uuid,
                    "p_amount": payload.amount,
                    "p_date": payload.date,
                },
            )
        ).one()
        if row.outcome == "not_found":
            raise HTTPException(404)
        if row.outcome in {"date_mismatch", "conflict"}:
            raise HTTPException(409)
        if row.outcome == "created":
            await run_credit_reconciliation(
                session,
                owner_id=actor.subject,
                goal_id=row.goal_id,
                local_date=row.local_date,
                logged_total=int(row.instance_logged_total),
                kept=bool(row.instance_kept),
            )
            ev = Event(
                event_id=uuid4(),
                stream=log_id,
                seq=int(row.version),
                kind="activity.log.revised",
                resource_id=row.id,
                version=int(row.version),
                occurred_at=datetime.now(UTC),
            )
            await enqueue(session, ev, ("activity.projection.sync", "goals.streaks.reconcile"))
    return _to_log_view(row)


async def patch_log(
    db: Database,
    *,
    actor: Actor,
    log_id: UUID,
    payload: ActivityLogPatchRequest,
) -> ActivityLogView:
    async with scoped(db, actor, "activity.log.patch", log_id) as session:
        row = (
            await session.execute(
                text(
                    "SELECT outcome, id, goal_id, instance_id, client_uuid, local_date, "
                    "amount, version, logged_at, updated_at, instance_logged_total, instance_kept "
                    "FROM activity.patch_log(:p_id, :p_owner, :p_amount, :p_version)"
                ),
                {
                    "p_id": log_id,
                    "p_owner": actor.subject,
                    "p_amount": payload.amount,
                    "p_version": payload.version,
                },
            )
        ).one()
        if row.outcome == "not_found":
            raise HTTPException(404)
        if row.outcome == "cutoff_expired":
            raise HTTPException(403)
        if row.outcome == "conflict":
            raise HTTPException(409)
        await run_credit_reconciliation(
            session,
            owner_id=actor.subject,
            goal_id=row.goal_id,
            local_date=row.local_date,
            logged_total=int(row.instance_logged_total),
            kept=bool(row.instance_kept),
        )
        ev = Event(
            event_id=uuid4(),
            stream=log_id,
            seq=int(row.version),
            kind="activity.log.revised",
            resource_id=row.id,
            version=int(row.version),
            occurred_at=datetime.now(UTC),
        )
        await enqueue(session, ev, ("activity.projection.sync", "goals.streaks.reconcile"))
    return _to_log_view(row)


async def delete_log(db: Database, *, actor: Actor, log_id: UUID) -> None:
    async with scoped(db, actor, "activity.log.delete", log_id) as session:
        row = (
            await session.execute(
                text(
                    "SELECT outcome, goal_id, local_date, version, "
                    "instance_logged_total, instance_kept "
                    "FROM activity.delete_log(:p_id, :p_owner)"
                ),
                {"p_id": log_id, "p_owner": actor.subject},
            )
        ).one()
        if row.outcome == "not_found":
            raise HTTPException(404)
        await run_credit_reconciliation(
            session,
            owner_id=actor.subject,
            goal_id=row.goal_id,
            local_date=row.local_date,
            logged_total=int(row.instance_logged_total),
            kept=bool(row.instance_kept),
        )
        ev = Event(
            event_id=uuid4(),
            stream=log_id,
            seq=int(row.version),
            kind="activity.log.revised",
            resource_id=log_id,
            version=int(row.version),
            occurred_at=datetime.now(UTC),
        )
        await enqueue(session, ev, ("activity.projection.sync", "goals.streaks.reconcile"))


async def get_feed(
    db: Database,
    *,
    actor: Actor,
    feed_date: date | None = None,
    limit: int = 50,
) -> FeedResponse:
    bounded = max(1, min(limit, 100))
    async with scoped(db, actor, "activity.feed.read", actor.subject) as session:
        target_date = feed_date
        if target_date is None:
            target_date = (
                await session.execute(
                    text("SELECT goals.local_today(:p_owner)"),
                    {"p_owner": actor.subject},
                )
            ).scalar_one()
        rows = (
            await session.execute(
                text(
                    "SELECT id, goal_id, goal_title, unit, local_date, amount, version, logged_at "
                    "FROM activity.list_feed(:p_owner, :p_date, :p_limit)"
                ),
                {"p_owner": actor.subject, "p_date": target_date, "p_limit": bounded},
            )
        ).all()
    return FeedResponse(
        local_date=target_date,
        items=[
            FeedItemView(
                id=r.id,
                goal_id=r.goal_id,
                goal_title=str(r.goal_title),
                unit=str(r.unit),
                local_date=r.local_date,
                amount=int(r.amount),
                version=int(r.version),
                logged_at=r.logged_at,
            )
            for r in rows
        ],
        next_cursor=None,
    )
