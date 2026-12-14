"""Authorized stream parsing, change appending, and REST sync recovery."""

from __future__ import annotations

import json
from typing import Any
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db.runtime import Database
from app.core.security.context import Actor, scoped
from app.domains.sync.wire import StreamChangeView, StreamType, SyncResponse

_ALLOWED_TYPES: frozenset[str] = frozenset({"user", "circle"})


def parse_stream_key(raw: str) -> tuple[StreamType, UUID]:
    kind, sep, rest = raw.partition(":")
    if sep != ":" or kind not in _ALLOWED_TYPES:
        raise HTTPException(422)
    try:
        uid = UUID(rest)
    except ValueError:
        raise HTTPException(422) from None
    return kind, uid  # type: ignore[return-value]


async def can_access_stream(
    session: AsyncSession,
    *,
    principal_id: UUID,
    stream_type: StreamType,
    stream_id: UUID,
) -> bool:
    allowed = (
        await session.execute(
            text("SELECT sync.can_access_stream(:p_user, :p_type, :p_id)"),
            {"p_user": principal_id, "p_type": stream_type, "p_id": stream_id},
        )
    ).scalar_one()
    return bool(allowed)


async def append_stream_change(
    session: AsyncSession,
    *,
    stream_type: StreamType,
    stream_id: UUID,
    event_id: UUID,
    event_kind: str,
    resource_id: UUID,
    actor_id: UUID | None,
    payload: dict[str, Any],
    ttl_seconds: int = 86400,
) -> int:
    seq = (
        await session.execute(
            text(
                "SELECT sync.append_change("
                ":p_type, :p_id, :p_event, :p_kind, :p_res, :p_actor, "
                "CAST(:p_payload AS jsonb), :p_ttl)"
            ),
            {
                "p_type": stream_type,
                "p_id": stream_id,
                "p_event": event_id,
                "p_kind": event_kind,
                "p_res": resource_id,
                "p_actor": actor_id,
                "p_payload": json.dumps(payload),
                "p_ttl": ttl_seconds,
            },
        )
    ).scalar_one()
    return int(seq)


async def read_sync(
    db: Database,
    *,
    actor: Actor,
    stream: str,
    cursor: int,
    limit: int = 50,
) -> SyncResponse:
    stream_type, stream_id = parse_stream_key(stream)
    bounded = max(1, min(limit, 100))
    canonical = f"{stream_type}:{stream_id}"

    async with scoped(db, actor, "sync.read", stream_id) as session:
        allowed = await can_access_stream(
            session,
            principal_id=actor.subject,
            stream_type=stream_type,
            stream_id=stream_id,
        )
        if not allowed:
            raise HTTPException(403)
        rows = (
            await session.execute(
                text(
                    "SELECT snapshot_required, head_seq, seq, event_id, event_kind, "
                    "resource_id, payload, created_at "
                    "FROM sync.read_changes(:p_user, :p_type, :p_id, :p_cursor, :p_limit)"
                ),
                {
                    "p_user": actor.subject,
                    "p_type": stream_type,
                    "p_id": stream_id,
                    "p_cursor": cursor,
                    "p_limit": bounded,
                },
            )
        ).all()

    if not rows:
        return SyncResponse(
            stream=canonical,
            head_seq=max(0, cursor),
            snapshot_required=False,
            changes=[],
            next_cursor=max(0, cursor),
        )

    head_seq = int(rows[0].head_seq)
    if bool(rows[0].snapshot_required):
        return SyncResponse(
            stream=canonical,
            head_seq=head_seq,
            snapshot_required=True,
            changes=[],
            next_cursor=head_seq,
        )

    changes = [
        StreamChangeView(
            seq=int(r.seq),
            event_id=r.event_id,
            kind=str(r.event_kind),
            resource_id=r.resource_id,
            payload=dict(r.payload),
            created_at=r.created_at,
        )
        for r in rows
        if r.seq is not None
    ]
    next_cursor = changes[-1].seq if changes else max(0, cursor)
    return SyncResponse(
        stream=canonical,
        head_seq=head_seq,
        snapshot_required=False,
        changes=changes,
        next_cursor=next_cursor,
    )
