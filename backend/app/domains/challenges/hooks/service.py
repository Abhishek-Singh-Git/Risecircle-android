"""Synchronous challenge result hook calling competition.credits.reconcile_day."""

from __future__ import annotations

from datetime import date
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.competition.credits.service import DayReconcileResult, reconcile_day


async def on_challenge_result_changed(
    session: AsyncSession,
    *,
    member_id: UUID,
    circle_id: UUID,
    local_date: date,
    cause_id: UUID,
) -> DayReconcileResult:
    return await reconcile_day(
        session,
        member_id=member_id,
        circle_id=circle_id,
        local_date=local_date,
        cause_id=cause_id,
    )
