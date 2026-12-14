"""WebSocket /v1/events endpoint with handshake-verified actor state."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, WebSocket
from redis.asyncio import Redis

from app.core.db.runtime import Database
from app.core.realtime.hub import serve_websocket
from app.core.security.context import Actor

router = APIRouter(tags=["realtime"])


@router.websocket("/v1/events")
async def events_socket(websocket: WebSocket) -> None:
    actor = getattr(websocket.state, "ws_actor", None)
    session_id = getattr(websocket.state, "ws_session_id", None)
    expires_epoch = getattr(websocket.state, "ws_exp", None)
    db = getattr(websocket.app.state, "database", None)
    redis_client: Redis | None = getattr(websocket.app.state, "redis", None)
    if (
        not isinstance(actor, Actor)
        or not isinstance(session_id, UUID)
        or not isinstance(expires_epoch, float)
        or not isinstance(db, Database)
    ):
        await websocket.close(code=4401)
        return
    await serve_websocket(
        websocket,
        db=db,
        redis_client=redis_client,
        actor=actor,
        session_id=session_id,
        expires_epoch=expires_epoch,
    )
