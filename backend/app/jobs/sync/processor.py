"""Outbox worker that records stream changes and publishes short-lived Redis hints."""

from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.outbox.events import Event
from app.domains.sync.service import append_stream_change


async def sync_stream_effect(session: AsyncSession, event: Event) -> None:
    """Append minimal committed event metadata to the target stream."""
    if event.kind in {"circles.membership.revoked", "circles.disbanded"}:
        await append_stream_change(
            session,
            stream_type="user",
            stream_id=event.resource_id,
            event_id=event.event_id,
            event_kind=event.kind,
            resource_id=event.stream,
            actor_id=None,
            payload={"circle_id": str(event.stream)},
        )
