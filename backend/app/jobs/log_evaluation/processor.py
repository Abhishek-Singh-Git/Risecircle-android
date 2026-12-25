"""Outbox effect and periodic sweep for S52 log-based challenge evaluation."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db.runtime import Database
from app.core.outbox.events import Event
from app.domains.challenges.log_rules.service import (
    evaluate_attempt_logs,
    reconcile_owner_log_attempts,
)


async def log_evaluation_effect(session: AsyncSession, event: Event) -> None:
    """Evaluate a single attempt or all active log_rule attempts for an owner."""
    await session.execute(text("SELECT set_config('rise.scope', 'worker:challenges', true)"))
    db_now: datetime = (await session.execute(text("SELECT clock_timestamp()"))).scalar_one()

    att = (
        await session.execute(
            text(
                "SELECT id, participant_id FROM challenges.challenge_attempts "
                "WHERE id = :rid AND mode = 'log_rule'"
            ),
            {"rid": event.resource_id},
        )
    ).first()
    if att is not None:
        owner_id = UUID(str(att.participant_id))
        await session.execute(
            text("SELECT set_config('rise.actor', :actor, true)"),
            {"actor": str(owner_id)},
        )
        await session.execute(
            text("SELECT pg_advisory_xact_lock(hashtext(:key))"),
            {"key": f"log_eval:{owner_id}"},
        )
        await evaluate_attempt_logs(session, attempt_id=UUID(str(att.id)), as_of=db_now)
        return

    owner_id = event.resource_id
    await session.execute(
        text("SELECT set_config('rise.actor', :actor, true)"),
        {"actor": str(owner_id)},
    )
    await session.execute(
        text("SELECT pg_advisory_xact_lock(hashtext(:key))"),
        {"key": f"log_eval:{owner_id}"},
    )
    rows = (
        await session.execute(
            text(
                "SELECT id FROM challenges.challenge_attempts "
                "WHERE participant_id = :owner AND mode = 'log_rule' "
                "  AND state IN ('accepted', 'passed', 'failed') "
                "ORDER BY deadline ASC, id ASC"
            ),
            {"owner": owner_id},
        )
    ).all()
    for row in rows:
        await evaluate_attempt_logs(session, attempt_id=UUID(str(row.id)), as_of=db_now)


async def reconcile_due_log_attempts(
    db: Database,
    *,
    now: datetime | None = None,
    limit: int = 100,
) -> int:
    """Periodic catch-up for accepted log_rule attempts past their deadline."""
    ts = now or datetime.now(UTC)
    async with db.transaction() as session:
        await session.execute(text("SELECT set_config('rise.scope', 'worker:challenges', true)"))
        owners = (
            await session.execute(
                text(
                    "SELECT DISTINCT participant_id FROM challenges.challenge_attempts "
                    "WHERE mode = 'log_rule' AND state = 'accepted' AND deadline <= :now "
                    "ORDER BY participant_id ASC LIMIT :lim"
                ),
                {"now": ts, "lim": limit},
            )
        ).all()
    evaluated = 0
    for row in owners:
        results = await reconcile_owner_log_attempts(
            db, owner_id=UUID(str(row.participant_id)), as_of=ts
        )
        evaluated += len(results)
    return evaluated
