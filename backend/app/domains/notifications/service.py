"""Inbox read/mark-read and category notification preference services."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import text

from app.core.db.runtime import Database
from app.core.http.pagination import decode_page_cursor, encode_page_cursor
from app.core.security.context import Actor, scoped
from app.domains.notifications.wire import (
    Category,
    InboxItemView,
    InboxListResponse,
    NotificationPrefItem,
    NotificationPrefsResponse,
    NotificationPrefUpdateRequest,
)

_CATEGORIES: tuple[Category, ...] = (
    "membership",
    "support",
    "challenges",
    "chat",
    "rituals",
)


async def list_inbox(
    db: Database,
    *,
    actor: Actor,
    limit: int = 20,
    cursor: str | None = None,
) -> InboxListResponse:
    bounded = max(1, min(limit, 50))
    before_at: datetime | None = None
    before_id: UUID | None = None
    if cursor is not None:
        before_at, before_id = decode_page_cursor(cursor)
    async with scoped(db, actor, "notifications.inbox.list", actor.subject) as session:
        rows = (
            await session.execute(
                text(
                    "SELECT id, event_id, category, target_kind, target_id, summary, "
                    "created_at, expires_at, read_at "
                    "FROM notifications.list_inbox_page("
                    ":p_user, :p_before_at, :p_before_id, :p_limit)"
                ),
                {
                    "p_user": actor.subject,
                    "p_before_at": before_at,
                    "p_before_id": before_id,
                    "p_limit": bounded + 1,
                },
            )
        ).all()
    has_more = len(rows) > bounded
    page_rows = rows[:bounded]
    next_cursor = (
        encode_page_cursor(page_rows[-1].created_at, page_rows[-1].id)
        if has_more and page_rows
        else None
    )
    return InboxListResponse(
        items=[
            InboxItemView(
                id=r.id,
                event_id=r.event_id,
                category=str(r.category),  # type: ignore[arg-type]
                target_kind=str(r.target_kind),
                target_id=r.target_id,
                summary=str(r.summary),
                created_at=r.created_at,
                expires_at=r.expires_at,
                read_at=r.read_at,
            )
            for r in page_rows
        ],
        next_cursor=next_cursor,
        server_time=datetime.now(UTC),
    )


async def mark_inbox_read(db: Database, *, actor: Actor, item_id: UUID) -> None:
    async with scoped(db, actor, "notifications.inbox.read", item_id) as session:
        found = (
            await session.execute(
                text("SELECT notifications.mark_inbox_read(:p_id, :p_user)"),
                {"p_id": item_id, "p_user": actor.subject},
            )
        ).scalar_one()
    if not bool(found):
        raise HTTPException(404)


async def get_preferences(db: Database, *, actor: Actor) -> NotificationPrefsResponse:
    async with scoped(db, actor, "notifications.prefs.read", actor.subject) as session:
        rows = (
            await session.execute(
                text(
                    "SELECT category, push_enabled, quiet_hours_enabled "
                    "FROM notifications.get_prefs(:p_user)"
                ),
                {"p_user": actor.subject},
            )
        ).all()
    by_cat = {
        str(r.category): NotificationPrefItem(
            category=str(r.category),  # type: ignore[arg-type]
            push_enabled=bool(r.push_enabled),
            quiet_hours_enabled=bool(r.quiet_hours_enabled),
        )
        for r in rows
    }
    items = [
        by_cat.get(
            cat,
            NotificationPrefItem(
                category=cat,
                push_enabled=False,
                quiet_hours_enabled=True,
            ),
        )
        for cat in _CATEGORIES
    ]
    return NotificationPrefsResponse(items=items, server_time=datetime.now(UTC))


async def update_preferences(
    db: Database,
    *,
    actor: Actor,
    payload: NotificationPrefUpdateRequest,
) -> NotificationPrefsResponse:
    async with scoped(db, actor, "notifications.prefs.write", actor.subject) as session:
        for item in payload.items:
            await session.execute(
                text("SELECT notifications.upsert_pref(:p_user, :p_cat, :p_push, :p_quiet)"),
                {
                    "p_user": actor.subject,
                    "p_cat": item.category,
                    "p_push": item.push_enabled,
                    "p_quiet": item.quiet_hours_enabled,
                },
            )
    return await get_preferences(db, actor=actor)
