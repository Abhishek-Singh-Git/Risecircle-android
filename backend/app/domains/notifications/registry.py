"""Typed audience resolvers, quiet hours, and opaque inbox templates for S22."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.outbox.events import Event
from app.domains.notifications.wire import Category


@dataclass(frozen=True, slots=True)
class InboxDeliveryTarget:
    principal_id: UUID
    category: Category
    target_kind: str
    target_id: UUID
    actor_id: UUID | None
    summary: str
    ttl_days: int = 30


type AudienceResolver = Callable[[AsyncSession, Event], Awaitable[list[InboxDeliveryTarget]]]

_AUDIENCE_RESOLVERS: dict[str, AudienceResolver] = {}


def register_audience_resolver(event_kind: str, resolver: AudienceResolver) -> None:
    _AUDIENCE_RESOLVERS[event_kind] = resolver


def clear_audience_resolvers() -> None:
    _AUDIENCE_RESOLVERS.clear()


def is_quiet_hours(zone_name: str, now_utc: datetime | None = None) -> bool:
    """Return True during 22:00-08:00 recipient local time."""
    instant = now_utc or datetime.now(UTC)
    local_hour = instant.astimezone(ZoneInfo(zone_name)).hour
    return local_hour >= 22 or local_hour < 8


async def _membership_revoked_audience(
    session: AsyncSession, event: Event
) -> list[InboxDeliveryTarget]:
    # resource_id is the exited/removed member; stream is the circle_id.
    return [
        InboxDeliveryTarget(
            principal_id=event.resource_id,
            category="membership",
            target_kind="circle",
            target_id=event.stream,
            actor_id=None,
            summary="Your circle membership has ended.",
        )
    ]


register_audience_resolver("circles.membership.revoked", _membership_revoked_audience)


async def _chat_message_audience(session: AsyncSession, event: Event) -> list[InboxDeliveryTarget]:
    rows = (
        await session.execute(
            text(
                "SELECT principal_id, circle_id, sender_id "
                "FROM chat.active_recipients_for_message(:p_msg)"
            ),
            {"p_msg": event.resource_id},
        )
    ).all()
    return [
        InboxDeliveryTarget(
            principal_id=r.principal_id,
            category="chat",
            target_kind="circle",
            target_id=r.circle_id,
            actor_id=r.sender_id,
            summary="New circle message.",
        )
        for r in rows
    ]


register_audience_resolver("chat.message.created", _chat_message_audience)


async def resolve_targets(session: AsyncSession, event: Event) -> list[InboxDeliveryTarget]:
    """Resolve authorized audience targets for an outbox event."""
    resolver = _AUDIENCE_RESOLVERS.get(event.kind)
    if resolver is None:
        return []
    if event.kind in {"challenges.invited", "support.action.sent"}:
        # Worker-only RLS context for these two direct table reads.
        previous = await session.scalar(
            text(
                "SELECT coalesce(current_setting('rise.scope', true), '') "
                "WHERE current_user = 'worker'"
            )
        )
        if previous is not None:
            await session.execute(
                text("SELECT set_config('rise.scope', 'worker:notifications', true)")
            )
            targets = await resolver(session, event)
            await session.execute(
                text("SELECT set_config('rise.scope', :prior, true)"), {"prior": previous}
            )
            return targets
    return await resolver(session, event)


async def dispatch_event_to_inbox(session: AsyncSession, event: Event) -> int:
    """Materialize authorized, block-filtered inbox items idempotently for an event."""
    targets = await resolve_targets(session, event)
    if not targets:
        return 0
    inserted = 0
    now_at = datetime.now(UTC)
    for item in targets:
        if item.actor_id is not None:
            blocked = (
                await session.execute(
                    text("SELECT safety.is_blocked(:p_a, :p_b)"),
                    {"p_a": item.principal_id, "p_b": item.actor_id},
                )
            ).scalar_one()
            if bool(blocked):
                continue
        expires_at = now_at + timedelta(days=item.ttl_days)
        was_inserted = (
            await session.execute(
                text(
                    "SELECT notifications.upsert_inbox_item("
                    ":p_id, :p_user, :p_event, :p_cat, :p_tkind, :p_tid, "
                    ":p_actor, :p_summary, :p_expires)"
                ),
                {
                    "p_id": uuid4(),
                    "p_user": item.principal_id,
                    "p_event": event.event_id,
                    "p_cat": item.category,
                    "p_tkind": item.target_kind,
                    "p_tid": item.target_id,
                    "p_actor": item.actor_id,
                    "p_summary": item.summary[:140],
                    "p_expires": expires_at,
                },
            )
        ).scalar_one()
        if bool(was_inserted):
            inserted += 1
    return inserted
