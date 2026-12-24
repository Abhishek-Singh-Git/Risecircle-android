"""S46 service: quarantine upload authorization, single confirm, status."""

from __future__ import annotations

import base64
from datetime import UTC, datetime, timedelta
from typing import cast
from uuid import UUID, uuid4

from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from app.adapters.storage import StoragePort
from app.core.db.runtime import Database
from app.core.outbox.events import Event, enqueue
from app.core.security.context import Actor, scoped
from app.domains.media.intents.wire import (
    IntentState,
    MediaMime,
    UploadConfirmResponse,
    UploadIntentRequest,
    UploadIntentResponse,
    UploadStatusResponse,
)

IMAGE_MAX_BYTES = 8 * 1024 * 1024  # 8 MiB
VIDEO_MAX_BYTES = 25 * 1024 * 1024  # 25 MiB
INTENT_TTL = timedelta(minutes=15)
DAILY_GRANT_LIMIT = 30


def _kind_for_mime(mime: MediaMime) -> str:
    return "image" if mime.startswith("image/") else "video"


def _sha256_b64_from_hex(hex_digest: str) -> str:
    return base64.b64encode(bytes.fromhex(hex_digest)).decode("ascii")


def _as_state(raw: str) -> IntentState:
    return cast(IntentState, raw)


def _as_mime(raw: str) -> MediaMime:
    return cast(MediaMime, raw)


async def create_upload_intent(
    db: Database,
    storage: StoragePort,
    *,
    actor: Actor,
    attempt_id: UUID,
    payload: UploadIntentRequest,
) -> UploadIntentResponse:
    media_kind = _kind_for_mime(payload.kind)
    max_bytes = IMAGE_MAX_BYTES if media_kind == "image" else VIDEO_MAX_BYTES
    if payload.bytes > max_bytes:
        raise HTTPException(status_code=422, detail="payload_exceeds_kind_limit")

    now = datetime.now(UTC)
    intent_id = uuid4()
    object_key = f"quarantine/{actor.subject}/{attempt_id}/{intent_id}"
    expires_at = now + INTENT_TTL
    sha256_b64 = _sha256_b64_from_hex(payload.sha256)

    async with scoped(db, actor, "media.intent.create", attempt_id) as session:
        eligible = (
            await session.execute(
                text("SELECT media.is_eligible_attempt(:aid, :owner)"),
                {"aid": attempt_id, "owner": actor.subject},
            )
        ).scalar_one()
        if not eligible:
            raise HTTPException(status_code=403, detail="attempt_not_eligible_for_upload")

        daily_count = (
            await session.execute(
                text(
                    "SELECT count(*) FROM media.media_intents "
                    "WHERE owner_id = :owner AND created_at >= :since"
                ),
                {"owner": actor.subject, "since": now - timedelta(hours=24)},
            )
        ).scalar_one()
        if int(daily_count) >= DAILY_GRANT_LIMIT:
            raise HTTPException(
                status_code=429,
                detail="daily_upload_grant_limit_reached",
                headers={"Retry-After": "3600"},
            )

        try:
            await session.execute(
                text(
                    "INSERT INTO media.media_intents "
                    "(id, owner_id, attempt_id, object_key, kind, mime_type, "
                    "byte_length, sha256_hex, state, expires_at) "
                    "VALUES (:id, :owner, :aid, :key, :kind, :mime, :bytes, :sha, "
                    "'pending_upload', :exp)"
                ),
                {
                    "id": intent_id,
                    "owner": actor.subject,
                    "aid": attempt_id,
                    "key": object_key,
                    "kind": media_kind,
                    "mime": payload.kind,
                    "bytes": payload.bytes,
                    "sha": payload.sha256,
                    "exp": expires_at,
                },
            )
        except IntegrityError as exc:
            raise HTTPException(status_code=409, detail="live_intent_already_exists") from exc

    signed = storage.sign_conditional_put(
        key=object_key,
        content_type=payload.kind,
        content_length=payload.bytes,
        sha256_b64=sha256_b64,
        expires_seconds=int(INTENT_TTL.total_seconds()),
    )
    return UploadIntentResponse(
        intent_id=intent_id,
        url=signed.url,
        required_headers=signed.required_headers,
        expires_at=expires_at,
    )


async def confirm_upload_intent(
    db: Database,
    storage: StoragePort,
    *,
    actor: Actor,
    intent_id: UUID,
) -> UploadConfirmResponse:
    now = datetime.now(UTC)

    # 1. Read intent metadata without holding a DB lock across provider head_object
    async with scoped(db, actor, "media.intent.read", intent_id) as session:
        row = (
            await session.execute(
                text(
                    "SELECT id, owner_id, attempt_id, object_key, byte_length, "
                    "sha256_hex, state, expires_at "
                    "FROM media.media_intents WHERE id = :iid"
                ),
                {"iid": intent_id},
            )
        ).first()
        if row is None:
            raise HTTPException(status_code=404, detail="upload_intent_not_found")
        if str(row.state) != "pending_upload":
            raise HTTPException(status_code=409, detail="intent_not_pending")
        if now >= row.expires_at:
            raise HTTPException(status_code=409, detail="intent_expired")
        object_key = str(row.object_key)
        expected_bytes = int(row.byte_length)
        expected_b64 = _sha256_b64_from_hex(str(row.sha256_hex))

    # 2. Provider metadata check outside DB transaction/lock
    meta = storage.head_object(key=object_key)
    if meta is None:
        raise HTTPException(status_code=409, detail="upload_missing")

    mismatch = meta.size != expected_bytes or meta.sha256_b64 != expected_b64
    if mismatch:
        storage.delete_object(key=object_key)
        async with scoped(db, actor, "media.intent.reject", intent_id) as session:
            await session.execute(
                text(
                    "UPDATE media.media_intents "
                    "SET state = 'rejected', rejection_reason = 'checksum_or_size_mismatch', "
                    "updated_at = :now "
                    "WHERE id = :iid AND state = 'pending_upload'"
                ),
                {"iid": intent_id, "now": now},
            )
            await session.execute(
                text(
                    "INSERT INTO media.delete_receipts (id, intent_id, object_key, reason) "
                    "VALUES (:id, :iid, :key, 'purged')"
                ),
                {"id": uuid4(), "iid": intent_id, "key": object_key},
            )
        raise HTTPException(status_code=422, detail="checksum_or_size_mismatch")

    # 3. Compare state under row lock and enqueue validation exactly once
    async with scoped(db, actor, "media.intent.confirm", intent_id) as session:
        locked = (
            await session.execute(
                text(
                    "SELECT id, attempt_id, state, expires_at "
                    "FROM media.media_intents WHERE id = :iid FOR UPDATE"
                ),
                {"iid": intent_id},
            )
        ).first()
        if locked is None:
            raise HTTPException(status_code=404, detail="upload_intent_not_found")
        if str(locked.state) != "pending_upload":
            raise HTTPException(status_code=409, detail="already_confirmed")
        now = (await session.execute(text("SELECT infra.decision_time()"))).scalar_one()
        if now >= locked.expires_at:
            raise HTTPException(status_code=409, detail="intent_expired")

        await session.execute(
            text(
                "UPDATE media.media_intents "
                "SET state = 'confirmed', confirmed_at = :now, updated_at = :now "
                "WHERE id = :iid"
            ),
            {"iid": intent_id, "now": now},
        )
        await enqueue(
            session,
            Event(
                event_id=uuid4(),
                stream=intent_id,
                seq=1,
                version=1,
                kind="media.validation.requested",
                resource_id=intent_id,
                occurred_at=now,
            ),
            ("media.validation.process",),
        )
    return UploadConfirmResponse(intent_id=intent_id, state="confirmed")


async def get_upload_status(
    db: Database,
    *,
    actor: Actor,
    intent_id: UUID,
) -> UploadStatusResponse:
    async with scoped(db, actor, "media.intent.status", intent_id) as session:
        row = (
            await session.execute(
                text(
                    "SELECT i.id, i.attempt_id, i.mime_type, i.state, i.rejection_reason, "
                    "i.expires_at, a.id AS asset_id "
                    "FROM media.media_intents i "
                    "LEFT JOIN media.media_assets a ON a.intent_id = i.id "
                    "AND a.owner_id = i.owner_id AND a.attempt_id = i.attempt_id "
                    "AND i.state = 'ready' AND a.attached_at IS NULL "
                    "AND a.expires_at > clock_timestamp() "
                    "AND EXISTS (SELECT 1 FROM challenges.challenge_attempts t "
                    "WHERE t.id = i.attempt_id AND t.participant_id = i.owner_id "
                    "AND t.mode = 'manual_proof' AND t.state = 'accepted' "
                    "AND t.deadline > clock_timestamp() "
                    "AND challenges.is_circle_member(t.circle_id, t.participant_id) "
                    "AND challenges.is_circle_member(t.circle_id, t.reviewer_id) "
                    "AND NOT challenges.is_blocked_pair(t.participant_id, t.reviewer_id)) "
                    "WHERE i.id = :iid AND i.owner_id = :owner"
                ),
                {"iid": intent_id, "owner": actor.subject},
            )
        ).first()
        if row is None:
            raise HTTPException(status_code=404, detail="upload_intent_not_found")
        return UploadStatusResponse(
            intent_id=UUID(str(row.id)),
            attempt_id=UUID(str(row.attempt_id)),
            asset_id=row.asset_id,
            kind=_as_mime(str(row.mime_type)),
            state=_as_state(str(row.state)),
            rejection_reason=str(row.rejection_reason)
            if row.rejection_reason is not None
            else None,
            expires_at=row.expires_at,
        )
