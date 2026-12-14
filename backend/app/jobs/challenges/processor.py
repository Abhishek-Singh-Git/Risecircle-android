"""Idempotent worker handler for S44 challenge notifications and lifecycle cleanup."""

from __future__ import annotations

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.outbox.events import Event


async def challenge_lifecycle_effect(session: AsyncSession, event: Event) -> None:
    """Void pending/active attempts when a member leaves/is removed or circle disbands."""
    if event.kind == "circles.membership.revoked":
        await session.execute(
            text(
                "UPDATE challenges.challenge_attempts "
                "SET state = 'voided', version = version + 1 "
                "WHERE circle_id = :cid AND (participant_id = :pid OR reviewer_id = :pid) "
                "AND state IN ('invited', 'accepted', 'submitted', 'waiting_review')"
            ),
            {"cid": event.stream, "pid": event.resource_id},
        )
    elif event.kind == "circles.disbanded":
        await session.execute(
            text(
                "UPDATE challenges.challenge_attempts "
                "SET state = 'voided', version = version + 1 "
                "WHERE circle_id = :cid "
                "AND state IN ('invited', 'accepted', 'submitted', 'waiting_review')"
            ),
            {"cid": event.stream},
        )
