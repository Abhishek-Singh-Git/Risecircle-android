"""Circle chat and reaction services with transactional sync & outbox integration."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db.runtime import Database
from app.core.outbox.events import Event, enqueue
from app.core.security.context import Actor, scoped
from app.domains.chat.wire import (
    MessageAuthorView,
    MessageCreateRequest,
    MessageListResponse,
    MessageView,
    ReactionCounts,
    ReactionKind,
    ReactionPutRequest,
    ReactionSummaryResponse,
)
from app.domains.safety.registry import ResolvedTarget, register_target_resolver
from app.domains.sync.service import append_stream_change

_GROUP_CONTENT_TTL_DAYS = 90


async def _resolve_message_target(
    session: AsyncSession,
    reporter_id: UUID,
    target_id: UUID,
) -> ResolvedTarget | None:
    row = (
        await session.execute(
            text("SELECT found, subject_id FROM chat.resolve_report_target(:p_msg, :p_rep)"),
            {"p_msg": target_id, "p_rep": reporter_id},
        )
    ).first()
    if row is None or not bool(row.found):
        return None
    return ResolvedTarget(kind="message", target_id=target_id, owner_id=row.subject_id)


def register_chat_safety() -> None:
    register_target_resolver("message", _resolve_message_target)


async def list_messages(
    db: Database,
    *,
    actor: Actor,
    circle_id: UUID,
    limit: int = 30,
) -> MessageListResponse:
    bounded = max(1, min(limit, 50))
    async with scoped(db, actor, "chat.messages.list", circle_id) as session:
        is_member = (
            await session.execute(
                text("SELECT sync.can_access_stream(:p_user, 'circle', :p_circle)"),
                {"p_user": actor.subject, "p_circle": circle_id},
            )
        ).scalar_one()
        if not bool(is_member):
            raise HTTPException(403)
        rows = (
            await session.execute(
                text(
                    "SELECT id, circle_id, sender_id, sender_display_name, body, version, "
                    "heart_count, clap_count, thumbs_up_count, my_reaction, created_at "
                    "FROM chat.list_messages(:p_user, :p_circle, :p_limit)"
                ),
                {"p_user": actor.subject, "p_circle": circle_id, "p_limit": bounded},
            )
        ).all()

    items = [
        MessageView(
            id=r.id,
            circle_id=r.circle_id,
            sender=MessageAuthorView(
                id=r.sender_id,
                display_name=str(r.sender_display_name),
            ),
            text=str(r.body),
            version=int(r.version),
            reactions=ReactionCounts(
                heart=int(r.heart_count),
                clap=int(r.clap_count),
                thumbs_up=int(r.thumbs_up_count),
            ),
            my_reaction=r.my_reaction,
            created_at=r.created_at,
        )
        for r in rows
    ]
    return MessageListResponse(items=items, next_cursor=None)


async def send_message(
    db: Database,
    *,
    actor: Actor,
    circle_id: UUID,
    payload: MessageCreateRequest,
) -> MessageView:
    trimmed = payload.text.strip()
    if not trimmed or len(trimmed) > 2000:
        raise HTTPException(422)
    now_at = datetime.now(UTC)
    expires_at = now_at + timedelta(days=_GROUP_CONTENT_TTL_DAYS)
    msg_id = uuid4()

    async with scoped(db, actor, "chat.messages.create", circle_id) as session:
        row = (
            await session.execute(
                text(
                    "SELECT status, id, sender_display_name, body, version, "
                    "heart_count, clap_count, thumbs_up_count, my_reaction, created_at "
                    "FROM chat.create_message("
                    ":p_id, :p_circle, :p_sender, :p_client_uuid, :p_body, :p_expires)"
                ),
                {
                    "p_id": msg_id,
                    "p_circle": circle_id,
                    "p_sender": actor.subject,
                    "p_client_uuid": payload.client_uuid,
                    "p_body": trimmed,
                    "p_expires": expires_at,
                },
            )
        ).one()
        if row.status == "forbidden":
            raise HTTPException(403)
        if row.status == "conflict":
            raise HTTPException(409)

        if row.status == "created":
            ev_id = uuid4()
            seq = await append_stream_change(
                session,
                stream_type="circle",
                stream_id=circle_id,
                event_id=ev_id,
                event_kind="chat.message.created",
                resource_id=row.id,
                actor_id=actor.subject,
                payload={"message_id": str(row.id), "version": int(row.version)},
            )
            ev = Event(
                event_id=ev_id,
                stream=circle_id,
                seq=seq,
                kind="chat.message.created",
                resource_id=row.id,
                version=int(row.version),
                occurred_at=now_at,
            )
            await enqueue(
                session,
                ev,
                ("notifications.inbox.deliver", "devices.push.deliver"),
            )

    return MessageView(
        id=row.id,
        circle_id=circle_id,
        sender=MessageAuthorView(
            id=actor.subject,
            display_name=str(row.sender_display_name),
        ),
        text=str(row.body),
        version=int(row.version),
        reactions=ReactionCounts(
            heart=int(row.heart_count),
            clap=int(row.clap_count),
            thumbs_up=int(row.thumbs_up_count),
        ),
        my_reaction=row.my_reaction,
        created_at=row.created_at,
    )


async def delete_message(
    db: Database,
    *,
    actor: Actor,
    message_id: UUID,
) -> None:
    now_at = datetime.now(UTC)
    async with scoped(db, actor, "chat.messages.delete", message_id) as session:
        row = (
            await session.execute(
                text(
                    "SELECT outcome, circle_id, version FROM chat.delete_message(:p_id, :p_actor)"
                ),
                {"p_id": message_id, "p_actor": actor.subject},
            )
        ).one()
        if row.outcome == "not_found":
            raise HTTPException(404)
        if row.outcome == "forbidden":
            raise HTTPException(403)
        if row.outcome == "deleted":
            await append_stream_change(
                session,
                stream_type="circle",
                stream_id=row.circle_id,
                event_id=uuid4(),
                event_kind="chat.message.deleted",
                resource_id=message_id,
                actor_id=None,
                payload={
                    "message_id": str(message_id),
                    "version": int(row.version),
                    "tombstone": True,
                },
            )
    _ = now_at


async def put_reaction(
    db: Database,
    *,
    actor: Actor,
    message_id: UUID,
    payload: ReactionPutRequest,
) -> ReactionSummaryResponse:
    return await _mutate_reaction(db, actor=actor, message_id=message_id, kind=payload.kind)


async def delete_reaction(
    db: Database,
    *,
    actor: Actor,
    message_id: UUID,
) -> ReactionSummaryResponse:
    return await _mutate_reaction(db, actor=actor, message_id=message_id, kind=None)


async def _mutate_reaction(
    db: Database,
    *,
    actor: Actor,
    message_id: UUID,
    kind: ReactionKind | None,
) -> ReactionSummaryResponse:
    async with scoped(db, actor, "chat.reactions.write", message_id) as session:
        row = (
            await session.execute(
                text(
                    "SELECT outcome, circle_id, version, "
                    "heart_count, clap_count, thumbs_up_count, my_reaction "
                    "FROM chat.set_reaction(:p_msg, :p_actor, :p_kind)"
                ),
                {"p_msg": message_id, "p_actor": actor.subject, "p_kind": kind},
            )
        ).one()
        if row.outcome == "not_found":
            raise HTTPException(404)
        if row.outcome == "forbidden":
            raise HTTPException(403)
        if row.outcome == "updated":
            await append_stream_change(
                session,
                stream_type="circle",
                stream_id=row.circle_id,
                event_id=uuid4(),
                event_kind="chat.reaction.updated",
                resource_id=message_id,
                actor_id=actor.subject,
                payload={"message_id": str(message_id), "version": int(row.version)},
            )
    return ReactionSummaryResponse(
        message_id=message_id,
        version=int(row.version),
        reactions=ReactionCounts(
            heart=int(row.heart_count),
            clap=int(row.clap_count),
            thumbs_up=int(row.thumbs_up_count),
        ),
        my_reaction=row.my_reaction,
    )
