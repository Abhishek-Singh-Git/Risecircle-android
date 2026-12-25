"""Sweep expired, unconfirmed, and replaced quarantine uploads."""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from uuid import UUID, uuid4

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.adapters.storage import StoragePort
from app.core.db.runtime import Database
from app.core.outbox.events import Event


async def sweep_orphan_uploads_tx(
    session: AsyncSession,
    storage: StoragePort,
    *,
    now: datetime | None = None,
) -> int:
    ts = now or datetime.now(UTC)
    swept = 0
    await session.execute(text("SELECT set_config('rise.scope', 'worker:media', true)"))
    rows = (
        await session.execute(
            text(
                "SELECT id, object_key FROM media.media_intents "
                "WHERE state = 'pending_upload' AND expires_at <= :now "
                "FOR UPDATE SKIP LOCKED"
            ),
            {"now": ts},
        )
    ).all()
    for row in rows:
        intent_id = UUID(str(row.id))
        object_key = str(row.object_key)
        storage.delete_object(key=object_key)
        await session.execute(
            text(
                "UPDATE media.media_intents "
                "SET state = 'expired', updated_at = :now "
                "WHERE id = :iid"
            ),
            {"iid": intent_id, "now": ts},
        )
        await session.execute(
            text(
                "INSERT INTO media.delete_receipts (id, intent_id, object_key, reason) "
                "VALUES (:id, :iid, :key, 'expired')"
            ),
            {"id": uuid4(), "iid": intent_id, "key": object_key},
        )
        swept += 1
    return swept


async def sweep_orphan_uploads(
    db: Database,
    storage: StoragePort,
    *,
    now: datetime | None = None,
) -> int:
    async with db.transaction() as session:
        return await sweep_orphan_uploads_tx(session, storage, now=now)


def make_media_orphan_effect(
    storage: StoragePort | None,
) -> Callable[[AsyncSession, Event], Awaitable[None]]:
    async def _effect(session: AsyncSession, event: Event) -> None:
        if storage is None:
            logging.warning("media.orphans.sweep skipped: storage adapter unavailable")
            return
        await sweep_orphan_uploads_tx(session, storage, now=event.occurred_at)

    return _effect


async def media_orphan_effect(_session: AsyncSession, _event: Event) -> None:
    logging.warning("media.orphans.sweep invoked without bound storage adapter")
