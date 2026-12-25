"""Outbox handler and overdue check for S53 disputes (no invalid status writes)."""

from __future__ import annotations

import logging
from datetime import datetime
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db.runtime import Database
from app.core.outbox.events import Event


async def record_overdue_disputes(
    session: AsyncSession,
    *,
    case_id: UUID | None = None,
    now: datetime | None = None,
    limit: int = 100,
) -> int:
    """Flag open/assigned disputes past review_target_at without mutating CHECK-bounded status."""
    await session.execute(text("SELECT set_config('rise.scope', 'worker:disputes', true)"))
    ts = now or (await session.execute(text("SELECT clock_timestamp()"))).scalar_one()
    if case_id is not None:
        rows = (
            await session.execute(
                text(
                    "SELECT id, status, review_target_at FROM disputes.disputes "
                    "WHERE id = :cid AND status IN ('open', 'assigned') "
                    "  AND closed_at IS NULL AND review_target_at <= :now"
                ),
                {"cid": case_id, "now": ts},
            )
        ).all()
    else:
        rows = (
            await session.execute(
                text(
                    "SELECT id, status, review_target_at FROM disputes.disputes "
                    "WHERE status IN ('open', 'assigned') "
                    "  AND closed_at IS NULL AND review_target_at <= :now "
                    "ORDER BY review_target_at ASC LIMIT :lim"
                ),
                {"now": ts, "lim": limit},
            )
        ).all()
    for row in rows:
        logging.warning(
            "Dispute overdue for admin review case_id=%s status=%s",
            row.id,
            row.status,
        )
    return len(rows)


async def dispute_escalate_effect(session: AsyncSession, event: Event) -> None:
    # disputes.case.opened is enqueued immediately with occurred_at=opened_at; always compare
    # against database clock_timestamp() so newly opened cases are not falsely escalated.
    await record_overdue_disputes(session, case_id=event.resource_id)


async def check_overdue_disputes(db: Database, *, now: datetime | None = None) -> int:
    async with db.transaction() as session:
        return await record_overdue_disputes(session, now=now)
