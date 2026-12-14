"""Centralized live consent-grant evaluation."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession


async def evaluate_grant(
    session: AsyncSession,
    *,
    circle_id: UUID,
    doer_id: UUID,
    helper_id: UUID,
    scope: str,
    app_package: str | None = None,
) -> bool:
    """Evaluate active contract, version, membership, block, expiry, and hidden-app flags."""
    allowed = (
        await session.execute(
            text("SELECT consent.evaluate_grant(:p_circle, :p_doer, :p_helper, :p_scope, :p_pkg)"),
            {
                "p_circle": circle_id,
                "p_doer": doer_id,
                "p_helper": helper_id,
                "p_scope": scope,
                "p_pkg": app_package,
            },
        )
    ).scalar_one()
    return bool(allowed)
