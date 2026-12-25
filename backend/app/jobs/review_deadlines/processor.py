"""Review deadline outbox handler (S48)."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.outbox.events import Event
from app.domains.challenges.resolution.service import settle_attempt_result


async def review_due_effect(session: AsyncSession, event: Event) -> None:
    """Settle a single submission as unreviewed_pass only once review_due_at has elapsed."""
    await session.execute(text("SELECT set_config('rise.scope', 'worker:challenges', true)"))
    db_now: datetime = (await session.execute(text("SELECT clock_timestamp()"))).scalar_one()
    row = (
        await session.execute(
            text(
                "SELECT a.id AS attempt_id, a.state, a.version, s.review_due_at "
                "FROM challenges.submissions s "
                "JOIN challenges.challenge_attempts a ON a.id = s.attempt_id "
                "WHERE (s.id = :rid OR s.attempt_id = :aid) "
                "  AND s.resolved_at IS NULL "
                "  AND a.state = 'waiting_review' "
                "  AND s.review_due_at <= :now "
                "FOR UPDATE OF a"
            ),
            {"rid": event.resource_id, "aid": event.stream, "now": db_now},
        )
    ).first()
    if row is None:
        return
    await settle_attempt_result(
        session,
        attempt_id=UUID(str(row.attempt_id)),
        from_state=str(row.state),
        current_version=int(row.version),
        outcome="unreviewed_pass",
        reason="review_timeout",
        source="review_timeout",
        actor_id=None,
        resolved_at=row.review_due_at,
        qualification_date=row.review_due_at.date(),
    )
