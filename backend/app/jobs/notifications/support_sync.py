"""Worker handler for revoking/moderating support actions on block, report, or exit."""

from __future__ import annotations

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.outbox.events import Event


async def support_revocation_effect(session: AsyncSession, event: Event) -> None:
    if event.kind == "safety.relationship.blocked":
        # stream=blocker_id, resource_id=blocked_id
        await session.execute(
            text(
                "UPDATE support.support_actions SET status = 'revoked' "
                "WHERE status = 'sent' "
                "AND ((sender_id = :a AND target_id = :b) OR (sender_id = :b AND target_id = :a))"
            ),
            {"a": event.stream, "b": event.resource_id},
        )
    elif event.kind == "safety.report.created":
        await session.execute(
            text(
                "UPDATE support.support_actions SET status = 'moderated' "
                "WHERE id = :id AND status = 'sent'"
            ),
            {"id": event.resource_id},
        )
    elif event.kind == "circles.membership.revoked":
        await session.execute(
            text(
                "UPDATE support.support_actions SET status = 'revoked' "
                "WHERE circle_id = :cid AND (sender_id = :pid OR target_id = :pid) "
                "AND status = 'sent'"
            ),
            {"cid": event.stream, "pid": event.resource_id},
        )
    elif event.kind == "circles.disbanded":
        await session.execute(
            text(
                "UPDATE support.support_actions SET status = 'revoked' "
                "WHERE circle_id = :cid AND status = 'sent'"
            ),
            {"cid": event.stream},
        )
