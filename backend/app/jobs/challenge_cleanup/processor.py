"""S54 12-hour terminal list cleanup (never cascades to results, evidence, XP, or disputes)."""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db.runtime import Database
from app.core.outbox.events import Event


async def run_challenge_list_cleanup(
    db: Database,
    *,
    now: datetime | None = None,
) -> int:
    ts = now or datetime.now(UTC)
    archived = 0
    async with db.transaction() as session:
        await session.execute(text("SELECT set_config('rise.scope', 'worker:challenges', true)"))
        rows = (
            await session.execute(
                text(
                    "UPDATE challenges.challenge_attempts a "
                    "SET archived_at = :now "
                    "WHERE a.archived_at IS NULL "
                    "  AND a.state IN ("
                    "      'declined', 'passed', 'unreviewed_pass', 'failed', 'expired', 'voided'"
                    "  ) "
                    "  AND NOT EXISTS ("
                    "      SELECT 1 FROM disputes.disputes d "
                    "      WHERE d.attempt_id = a.id AND d.status IN ('open', 'assigned')"
                    "  ) "
                    "RETURNING a.id"
                ),
                {"now": ts},
            )
        ).all()
        archived = len(rows)
    return archived


async def challenge_cleanup_effect(_session: AsyncSession, _event: Event) -> None:
    return None
