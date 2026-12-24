"""S47 isolated media sanitization and asset lifecycle service."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from sqlalchemy import text

from app.adapters.media import MediaValidationError, sanitize_media
from app.adapters.storage import StoragePort
from app.core.db.runtime import Database
from app.core.outbox.events import Event, enqueue

UNATTACHED_TTL = timedelta(minutes=15)


async def process_validation_intent(
    db: Database,
    storage: StoragePort,
    *,
    intent_id: UUID,
    now: datetime | None = None,
) -> str:
    ts = now or datetime.now(UTC)

    # 1. Claim confirmed/validating intent (crash recovery safe)
    async with db.transaction() as session:
        await session.execute(text("SELECT set_config('rise.scope', 'worker:media', true)"))
        row = (
            await session.execute(
                text(
                    "SELECT i.id, i.owner_id, i.attempt_id, i.object_key, i.mime_type, "
                    "i.state, a.deadline "
                    "FROM media.media_intents i "
                    "JOIN challenges.challenge_attempts a ON a.id = i.attempt_id "
                    "WHERE i.id = :iid FOR UPDATE"
                ),
                {"iid": intent_id},
            )
        ).first()
        if row is None:
            return "missing"
        if str(row.state) not in {"confirmed", "validating"}:
            return str(row.state)
        await session.execute(
            text(
                "UPDATE media.media_intents "
                "SET state = 'validating', updated_at = :now WHERE id = :iid"
            ),
            {"iid": intent_id, "now": ts},
        )
        owner_id = UUID(str(row.owner_id))
        attempt_id = UUID(str(row.attempt_id))
        object_key = str(row.object_key)
        expected_mime = str(row.mime_type)
        deadline: datetime = row.deadline

    # 2. Fetch raw quarantine bytes & sanitize outside DB lock
    raw = storage.get_quarantine_bytes(key=object_key)
    if raw is None:
        async with db.transaction() as session:
            await session.execute(text("SELECT set_config('rise.scope', 'worker:media', true)"))
            await session.execute(
                text(
                    "UPDATE media.media_intents "
                    "SET state = 'rejected', rejection_reason = 'corrupt_container', "
                    "updated_at = :now WHERE id = :iid AND state = 'validating'"
                ),
                {"iid": intent_id, "now": ts},
            )
        return "rejected"

    try:
        sanitized = await asyncio.to_thread(sanitize_media, raw, expected_mime=expected_mime)
    except MediaValidationError as exc:
        storage.delete_object(key=object_key)
        async with db.transaction() as session:
            await session.execute(text("SELECT set_config('rise.scope', 'worker:media', true)"))
            await session.execute(
                text(
                    "UPDATE media.media_intents "
                    "SET state = 'rejected', rejection_reason = :reason, updated_at = :now "
                    "WHERE id = :iid AND state = 'validating'"
                ),
                {"iid": intent_id, "reason": exc.code, "now": ts},
            )
            await session.execute(
                text(
                    "INSERT INTO media.delete_receipts (id, intent_id, object_key, reason) "
                    "VALUES (:id, :iid, :key, 'purged')"
                ),
                {"id": uuid4(), "iid": intent_id, "key": object_key},
            )
        return "rejected"

    # 3. Store sanitized immutable asset and purge raw quarantine object
    asset_id = uuid4()
    sanitized_key = f"sanitized/{owner_id}/{attempt_id}/{asset_id}"
    storage.put_sanitized_bytes(
        key=sanitized_key, data=sanitized.data, content_type=sanitized.mime_type
    )
    storage.delete_object(key=object_key)
    asset_expires = min(ts + UNATTACHED_TTL, deadline)

    async with db.transaction() as session:
        await session.execute(
            text(
                "SELECT set_config('rise.actor', :actor, true), "
                "set_config('rise.operation', 'media.validation', true), "
                "set_config('rise.scope', 'worker:media', true)"
            ),
            {"actor": str(owner_id)},
        )
        locked = (
            await session.execute(
                text("SELECT state FROM media.media_intents WHERE id = :iid FOR UPDATE"),
                {"iid": intent_id},
            )
        ).first()
        if locked is None or str(locked.state) != "validating":
            storage.delete_object(key=sanitized_key)
            return "superseded"

        await session.execute(
            text(
                "INSERT INTO media.media_assets "
                "(id, intent_id, owner_id, attempt_id, sanitized_key, mime_type, "
                "byte_length, width, height, duration_ms, sha256_hex, expires_at) "
                "VALUES (:id, :iid, :owner, :aid, :skey, :mime, :bytes, :w, :h, :dur, :sha, :exp)"
            ),
            {
                "id": asset_id,
                "iid": intent_id,
                "owner": owner_id,
                "aid": attempt_id,
                "skey": sanitized_key,
                "mime": sanitized.mime_type,
                "bytes": sanitized.byte_length,
                "w": sanitized.width,
                "h": sanitized.height,
                "dur": sanitized.duration_ms,
                "sha": sanitized.sha256_hex,
                "exp": asset_expires,
            },
        )
        await session.execute(
            text(
                "UPDATE media.media_intents SET state = 'ready', updated_at = :now WHERE id = :iid"
            ),
            {"iid": intent_id, "now": ts},
        )
        await session.execute(
            text(
                "INSERT INTO media.delete_receipts (id, intent_id, object_key, reason) "
                "VALUES (:id, :iid, :key, 'purged')"
            ),
            {"id": uuid4(), "iid": intent_id, "key": object_key},
        )
        await session.execute(
            text("SELECT set_config('rise.scope', :scope, true)"),
            {"scope": str(intent_id)},
        )
        await enqueue(
            session,
            Event(
                event_id=uuid4(),
                stream=intent_id,
                seq=2,
                version=1,
                kind="media.asset.ready",
                resource_id=asset_id,
                occurred_at=ts,
            ),
            ("notifications.inbox.deliver",),
        )
    return "ready"


async def sweep_unattached_assets(
    db: Database,
    storage: StoragePort,
    *,
    now: datetime | None = None,
) -> int:
    ts = now or datetime.now(UTC)
    swept = 0
    async with db.transaction() as session:
        await session.execute(text("SELECT set_config('rise.scope', 'worker:media', true)"))
        rows = (
            await session.execute(
                text(
                    "SELECT id, intent_id, sanitized_key FROM media.media_assets "
                    "WHERE attached_at IS NULL AND expires_at <= :now "
                    "FOR UPDATE SKIP LOCKED"
                ),
                {"now": ts},
            )
        ).all()
        for row in rows:
            asset_id = UUID(str(row.id))
            intent_id = UUID(str(row.intent_id))
            skey = str(row.sanitized_key)
            storage.delete_object(key=skey)
            await session.execute(
                text("DELETE FROM media.media_assets WHERE id = :id"),
                {"id": asset_id},
            )
            await session.execute(
                text(
                    "UPDATE media.media_intents SET state = 'expired', updated_at = :now "
                    "WHERE id = :iid AND state = 'ready'"
                ),
                {"iid": intent_id, "now": ts},
            )
            await session.execute(
                text(
                    "INSERT INTO media.delete_receipts (id, intent_id, object_key, reason) "
                    "VALUES (:id, :iid, :key, 'expired')"
                ),
                {"id": uuid4(), "iid": intent_id, "key": skey},
            )
            swept += 1
    return swept
