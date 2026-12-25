"""Retry incomplete purge receipts and sweep expired view leases (S49)."""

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


async def run_media_purge_sweep_tx(
    session: AsyncSession,
    storage: StoragePort,
    *,
    now: datetime | None = None,
) -> int:
    ts = now or datetime.now(UTC)
    purged = 0
    await session.execute(text("SELECT set_config('rise.scope', 'worker:media', true)"))

    # 1. Retry incomplete purge receipts until storage confirms absence
    pending = (
        await session.execute(
            text(
                "SELECT id, sanitized_key FROM media.purge_receipts "
                "WHERE completed_at IS NULL FOR UPDATE SKIP LOCKED"
            )
        )
    ).all()
    for row in pending:
        skey = str(row.sanitized_key)
        storage.delete_object(key=skey)
        if storage.head_object(key=skey) is None:
            await session.execute(
                text(
                    "UPDATE media.purge_receipts "
                    "SET completed_at = :now, attempts = attempts + 1 WHERE id = :id"
                ),
                {"id": UUID(str(row.id)), "now": ts},
            )
            purged += 1
        else:
            await session.execute(
                text("UPDATE media.purge_receipts SET attempts = attempts + 1 WHERE id = :id"),
                {"id": UUID(str(row.id))},
            )

    # 2. Sweep expired claimed leases (60s interrupted lease expiry)
    expired_leases = (
        await session.execute(
            text(
                "SELECT g.id, g.asset_id, a.sanitized_key "
                "FROM media.view_grants g "
                "JOIN media.media_assets a ON a.id = g.asset_id "
                "WHERE g.claimed_at IS NOT NULL AND g.confirmed_at IS NULL "
                "AND g.revoked_at IS NULL AND g.lease_end <= :now "
                "FOR UPDATE OF g SKIP LOCKED"
            ),
            {"now": ts},
        )
    ).all()
    for row in expired_leases:
        skey = str(row.sanitized_key)
        storage.delete_object(key=skey)
        done = storage.head_object(key=skey) is None
        await session.execute(
            text("UPDATE media.view_grants SET revoked_at = :now WHERE id = :gid"),
            {"gid": UUID(str(row.id)), "now": ts},
        )
        await session.execute(
            text(
                "INSERT INTO media.purge_receipts "
                "(id, asset_id, sanitized_key, reason, completed_at, attempts) "
                "VALUES (:id, :asset, :key, 'lease_expired', :comp, 1)"
            ),
            {
                "id": uuid4(),
                "asset": UUID(str(row.asset_id)),
                "key": skey,
                "comp": ts if done else None,
            },
        )
        if done:
            purged += 1
    return purged


async def run_media_purge_sweep(
    db: Database,
    storage: StoragePort,
    *,
    now: datetime | None = None,
) -> int:
    async with db.transaction() as session:
        return await run_media_purge_sweep_tx(session, storage, now=now)


def make_media_purge_effect(
    storage: StoragePort | None,
) -> Callable[[AsyncSession, Event], Awaitable[None]]:
    async def _effect(session: AsyncSession, event: Event) -> None:
        if storage is None:
            logging.warning("media.purge.sweep skipped: storage adapter unavailable")
            return
        await run_media_purge_sweep_tx(session, storage, now=event.occurred_at)

    return _effect


async def media_purge_effect(_session: AsyncSession, _event: Event) -> None:
    logging.warning("media.purge.sweep invoked without bound storage adapter")
