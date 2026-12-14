"""Bounded WebSocket connection registry, frame validation, and live reauthorization."""

from __future__ import annotations

import asyncio
import contextlib
import json
import time
from dataclasses import dataclass, field
from typing import Any, Literal
from uuid import UUID

from fastapi import WebSocket, WebSocketDisconnect
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from redis.asyncio import Redis
from sqlalchemy import text

from app.adapters.redis.pubsub import LiveEventHint, channel_for_stream
from app.core.db.runtime import Database
from app.core.security.context import Actor, verify_live_session
from app.domains.sessions.events import register_invalidation_handler
from app.domains.sync.service import can_access_stream, parse_stream_key

MAX_SUBSCRIPTIONS = 32
MAX_FRAME_BYTES = 4096
OUTBOUND_QUEUE_SIZE = 64


class InboundFrame(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: Literal["subscribe", "unsubscribe", "ack", "ping"]
    streams: list[str] = Field(default_factory=list, max_length=MAX_SUBSCRIPTIONS)
    stream: str | None = Field(default=None, max_length=64)
    seq: int | None = Field(default=None, ge=0)


@dataclass(slots=True, eq=False)
class LiveConnection:
    websocket: WebSocket
    actor: Actor
    session_id: UUID
    expires_epoch: float
    subscriptions: set[str] = field(default_factory=set)
    outbound: asyncio.Queue[dict[str, Any]] = field(
        default_factory=lambda: asyncio.Queue(maxsize=OUTBOUND_QUEUE_SIZE)
    )
    closed: bool = False

    def enqueue_drop_on_overflow(self, payload: dict[str, Any]) -> bool:
        try:
            self.outbound.put_nowait(payload)
            return True
        except asyncio.QueueFull:
            return False


_ACTIVE_BY_SESSION: dict[UUID, set[LiveConnection]] = {}


def active_connections_for_session(session_id: UUID) -> list[LiveConnection]:
    return list(_ACTIVE_BY_SESSION.get(session_id, ()))


async def _on_session_invalidated(principal_id: UUID, session_id: UUID, reason: str) -> None:
    del principal_id, reason
    for conn in active_connections_for_session(session_id):
        conn.closed = True
        with contextlib.suppress(Exception):
            await conn.websocket.close(code=4401)


def register_realtime_invalidation_handler() -> None:
    register_invalidation_handler("realtime.close", _on_session_invalidated)


async def _is_delivery_authorized(
    db: Database,
    conn: LiveConnection,
    hint: LiveEventHint,
) -> bool:
    if conn.closed or time.time() >= conn.expires_epoch:
        return False
    if not await verify_live_session(db, conn.actor, conn.session_id):
        return False
    try:
        stype, sid = parse_stream_key(hint.stream)
    except Exception:
        return False
    async with db.transaction() as session:
        allowed = await can_access_stream(
            session,
            principal_id=conn.actor.subject,
            stream_type=stype,
            stream_id=sid,
        )
        if not allowed:
            return False
        if hint.actor_id is not None:
            blocked = (
                await session.execute(
                    text("SELECT safety.is_blocked(:p_a, :p_b)"),
                    {"p_a": conn.actor.subject, "p_b": UUID(hint.actor_id)},
                )
            ).scalar_one()
            if bool(blocked):
                return False
    return True


async def serve_websocket(
    websocket: WebSocket,
    *,
    db: Database,
    redis_client: Redis | None,
    actor: Actor,
    session_id: UUID,
    expires_epoch: float,
) -> None:
    await websocket.accept()
    conn = LiveConnection(
        websocket=websocket,
        actor=actor,
        session_id=session_id,
        expires_epoch=expires_epoch,
    )
    _ACTIVE_BY_SESSION.setdefault(session_id, set()).add(conn)

    pubsub = redis_client.pubsub() if redis_client is not None else None

    async def _sender() -> None:
        while not conn.closed:
            msg = await conn.outbound.get()
            await websocket.send_text(json.dumps(msg))

    async def _redis_reader() -> None:
        if pubsub is None:
            return
        while not conn.closed:
            if not conn.subscriptions:
                await asyncio.sleep(0.05)
                continue
            message = await pubsub.get_message(ignore_subscribe_messages=True, timeout=0.25)
            if message is None:
                continue
            raw_data = message.get("data")
            if raw_data is None:
                continue
            hint = LiveEventHint.from_json(raw_data)
            if hint is None or hint.stream not in conn.subscriptions:
                continue
            if not await _is_delivery_authorized(db, conn, hint):
                conn.closed = True
                with contextlib.suppress(Exception):
                    await websocket.close(code=4403)
                break
            ok = conn.enqueue_drop_on_overflow(
                {
                    "type": "hint",
                    "stream": hint.stream,
                    "seq": hint.seq,
                    "event_id": hint.event_id,
                    "kind": hint.kind,
                }
            )
            if not ok:
                # Slow subscriber triggers REST backfill on reconnect.
                conn.closed = True
                with contextlib.suppress(Exception):
                    await websocket.close(code=1008)
                break

    sender_task = asyncio.create_task(_sender())
    redis_task = asyncio.create_task(_redis_reader())
    try:
        while not conn.closed:
            if time.time() >= conn.expires_epoch:
                await websocket.close(code=4401)
                break
            raw = await websocket.receive_text()
            if len(raw.encode("utf-8")) > MAX_FRAME_BYTES:
                await websocket.close(code=1009)
                break
            try:
                frame = InboundFrame.model_validate_json(raw)
            except ValidationError:
                await websocket.close(code=4403)
                break

            if frame.type == "ping":
                conn.enqueue_drop_on_overflow({"type": "pong"})
                continue

            if frame.type == "ack":
                continue

            if frame.type == "unsubscribe":
                for raw_stream in frame.streams:
                    try:
                        stype, sid = parse_stream_key(raw_stream)
                    except Exception:
                        await websocket.close(code=4403)
                        conn.closed = True
                        break
                    canonical = f"{stype}:{sid}"
                    if canonical in conn.subscriptions:
                        conn.subscriptions.remove(canonical)
                        if pubsub is not None:
                            await pubsub.unsubscribe(channel_for_stream(stype, sid))
                continue

            if frame.type == "subscribe":
                if not await verify_live_session(db, actor, session_id):
                    await websocket.close(code=4401)
                    break
                for raw_stream in frame.streams:
                    if len(conn.subscriptions) >= MAX_SUBSCRIPTIONS:
                        await websocket.close(code=1008)
                        conn.closed = True
                        break
                    try:
                        stype, sid = parse_stream_key(raw_stream)
                    except Exception:
                        await websocket.close(code=4403)
                        conn.closed = True
                        break
                    canonical = f"{stype}:{sid}"
                    async with db.transaction() as session:
                        allowed = await can_access_stream(
                            session,
                            principal_id=actor.subject,
                            stream_type=stype,
                            stream_id=sid,
                        )
                        if not allowed:
                            await websocket.close(code=4403)
                            conn.closed = True
                            break
                        head_seq = int(
                            (
                                await session.execute(
                                    text("SELECT sync.head_seq(:p_type, :p_id)"),
                                    {"p_type": stype, "p_id": sid},
                                )
                            ).scalar_one()
                        )
                    conn.subscriptions.add(canonical)
                    if pubsub is not None:
                        await pubsub.subscribe(channel_for_stream(stype, sid))
                    conn.enqueue_drop_on_overflow(
                        {"type": "subscribed", "stream": canonical, "head_seq": head_seq}
                    )
    except WebSocketDisconnect:
        pass
    finally:
        conn.closed = True
        sender_task.cancel()
        redis_task.cancel()
        await asyncio.gather(sender_task, redis_task, return_exceptions=True)
        if pubsub is not None:
            await pubsub.aclose()
        peers = _ACTIVE_BY_SESSION.get(session_id)
        if peers is not None:
            peers.discard(conn)
            if not peers:
                _ACTIVE_BY_SESSION.pop(session_id, None)
