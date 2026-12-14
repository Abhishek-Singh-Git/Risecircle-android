"""In-transaction credit reconciliation hook registry for activity log mutations."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from datetime import date
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

CreditReconciler = Callable[[AsyncSession, UUID, UUID, date, int, bool], Awaitable[None]]
_RECONCILERS: dict[str, CreditReconciler] = {}


def register_credit_reconciler(name: str, reconciler: CreditReconciler) -> None:
    _RECONCILERS[name] = reconciler


def clear_credit_reconcilers() -> None:
    _RECONCILERS.clear()


async def run_credit_reconciliation(
    session: AsyncSession,
    *,
    owner_id: UUID,
    goal_id: UUID,
    local_date: date,
    logged_total: int,
    kept: bool,
) -> None:
    for reconciler in list(_RECONCILERS.values()):
        await reconciler(session, owner_id, goal_id, local_date, logged_total, kept)
