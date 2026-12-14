"""S49 service: one-time view grants, non-resumable gateway stream, and hard purge."""

from __future__ import annotations

import secrets
from datetime import datetime, timedelta
from uuid import UUID, uuid4

from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from app.adapters.storage import StoragePort
from app.core.db.runtime import Database
from app.core.security.context import Actor, scoped
from app.domains.media.view.wire import ViewGrantResponse

GRANT_TTL = timedelta(seconds=60)


async def create_view_grant(
    db: Database,
    *,
    actor: Actor,
    attempt_id: UUID,
    session_id: UUID,
) -> ViewGrantResponse:
    async with scoped(db, actor, "media.view.grant", attempt_id) as session:
        db_now: datetime = (await session.execute(text("SELECT clock_timestamp()"))).scalar_one()

        att = (
            await session.execute(
                text(
                    "SELECT id, circle_id, participant_id, reviewer_id, state "
                    "FROM challenges.challenge_attempts WHERE id = :aid"
                ),
                {"aid": attempt_id},
            )
        ).first()
        if att is None:
            raise HTTPException(status_code=404, detail="attempt_not_found")
        if UUID(str(att.reviewer_id)) != actor.subject:
            raise HTTPException(status_code=403, detail="not_attempt_reviewer")
        if str(att.state) != "waiting_review":
            raise HTTPException(status_code=409, detail="attempt_not_waiting_review")

        mem_ok = (
            await session.execute(
                text(
                    "SELECT challenges.is_circle_member(:cid, :rev) "
                    "AND NOT challenges.is_blocked_pair(:part, :rev)"
                ),
                {
                    "cid": UUID(str(att.circle_id)),
                    "rev": actor.subject,
                    "part": UUID(str(att.participant_id)),
                },
            )
        ).scalar_one()
        if not mem_ok:
            raise HTTPException(status_code=403, detail="reviewer_access_revoked")

        asset_row = (
            await session.execute(
                text("SELECT * FROM media.get_review_asset(:aid, :rev)"),
                {"aid": attempt_id, "rev": actor.subject},
            )
        ).first()
        if asset_row is None:
            raise HTTPException(status_code=410, detail="proof_unavailable")
        if db_now >= asset_row.review_due_at:
            raise HTTPException(status_code=410, detail="review_window_expired")

        asset_id = UUID(str(asset_row.asset_id))
        spent = (
            await session.execute(
                text(
                    "SELECT 1 FROM media.view_grants "
                    "WHERE asset_id = :asset "
                    "AND (claimed_at IS NOT NULL OR confirmed_at IS NOT NULL)"
                ),
                {"asset": asset_id},
            )
        ).first()
        if spent is not None:
            raise HTTPException(status_code=410, detail="proof_already_viewed")

        grant_id = uuid4()
        jti = uuid4()
        opaque = secrets.token_urlsafe(32)
        expires_at = min(db_now + GRANT_TTL, asset_row.review_due_at)

        try:
            await session.execute(
                text(
                    "INSERT INTO media.view_grants "
                    "(id, jti, sid, asset_id, attempt_id, reviewer_id, opaque_token, expires_at) "
                    "VALUES (:id, :jti, :sid, :asset, :aid, :rev, :tok, :exp)"
                ),
                {
                    "id": grant_id,
                    "jti": jti,
                    "sid": session_id,
                    "asset": asset_id,
                    "aid": attempt_id,
                    "rev": actor.subject,
                    "tok": opaque,
                    "exp": expires_at,
                },
            )
        except IntegrityError as exc:
            raise HTTPException(status_code=409, detail="active_grant_exists") from exc

    return ViewGrantResponse(
        grant_id=grant_id,
        path=f"/v1/media/view/{opaque}",
        expires_at=expires_at,
    )


async def redeem_view_stream(
    db: Database,
    storage: StoragePort,
    *,
    actor: Actor,
    opaque: str,
) -> tuple[bytes, str]:
    async with scoped(db, actor, "media.view.redeem", actor.subject) as session:
        db_now: datetime = (await session.execute(text("SELECT clock_timestamp()"))).scalar_one()

        grant = (
            await session.execute(
                text(
                    "SELECT g.id, g.asset_id, g.attempt_id, g.reviewer_id, g.expires_at, "
                    "g.claimed_at, g.confirmed_at, g.revoked_at "
                    "FROM media.view_grants g "
                    "WHERE g.opaque_token = :tok FOR UPDATE"
                ),
                {"tok": opaque},
            )
        ).first()
        if grant is None:
            raise HTTPException(status_code=404, detail="grant_not_found")
        if UUID(str(grant.reviewer_id)) != actor.subject:
            raise HTTPException(status_code=403, detail="forbidden")
        if (
            grant.claimed_at is not None
            or grant.confirmed_at is not None
            or grant.revoked_at is not None
            or db_now >= grant.expires_at
        ):
            raise HTTPException(status_code=410, detail="grant_spent_or_expired")

        asset_row = (
            await session.execute(
                text("SELECT * FROM media.get_review_asset(:aid, :rev)"),
                {"aid": UUID(str(grant.attempt_id)), "rev": actor.subject},
            )
        ).first()
        if asset_row is None or db_now >= asset_row.review_due_at:
            raise HTTPException(status_code=410, detail="review_window_expired")

        await session.execute(
            text(
                "UPDATE media.view_grants SET claimed_at = :now, lease_end = :lease WHERE id = :gid"
            ),
            {"gid": UUID(str(grant.id)), "now": db_now, "lease": db_now + GRANT_TTL},
        )
        sanitized_key = str(asset_row.sanitized_key)
        mime_type = str(asset_row.mime_type)

    try:
        data = storage.get_quarantine_bytes(key=sanitized_key)
    except Exception:
        data = None
    if data is None:
        raise HTTPException(status_code=410, detail="proof_purged")
    return data, mime_type


async def confirm_view_and_purge(
    db: Database,
    storage: StoragePort,
    *,
    actor: Actor,
    grant_id: UUID,
) -> None:
    sanitized_key: str | None = None
    asset_id: UUID | None = None
    async with scoped(db, actor, "media.view.confirm", grant_id) as session:
        db_now: datetime = (await session.execute(text("SELECT clock_timestamp()"))).scalar_one()

        grant = (
            await session.execute(
                text(
                    "SELECT id, asset_id, attempt_id, reviewer_id, claimed_at, confirmed_at "
                    "FROM media.view_grants WHERE id = :gid FOR UPDATE"
                ),
                {"gid": grant_id},
            )
        ).first()
        if grant is None:
            raise HTTPException(status_code=404, detail="grant_not_found")
        if UUID(str(grant.reviewer_id)) != actor.subject:
            raise HTTPException(status_code=403, detail="forbidden")
        if grant.claimed_at is None:
            raise HTTPException(status_code=409, detail="grant_not_claimed")
        if grant.confirmed_at is not None:
            return

        asset_row = (
            await session.execute(
                text("SELECT * FROM media.get_review_asset(:aid, :rev)"),
                {"aid": UUID(str(grant.attempt_id)), "rev": actor.subject},
            )
        ).first()
        if asset_row is not None:
            asset_id = UUID(str(asset_row.asset_id))
            sanitized_key = str(asset_row.sanitized_key)

        await session.execute(
            text("UPDATE media.view_grants SET confirmed_at = :now WHERE id = :gid"),
            {"gid": grant_id, "now": db_now},
        )

    if sanitized_key is not None and asset_id is not None:
        deleted_ok = False
        try:
            storage.delete_object(key=sanitized_key)
            deleted_ok = storage.head_object(key=sanitized_key) is None
        except Exception:
            deleted_ok = False
        async with scoped(db, actor, "media.view.purge", asset_id) as session:
            await session.execute(
                text(
                    "INSERT INTO media.purge_receipts "
                    "(id, asset_id, sanitized_key, reason, completed_at, attempts) "
                    "VALUES (:id, :asset, :key, 'confirmed', :comp, 1)"
                ),
                {
                    "id": uuid4(),
                    "asset": asset_id,
                    "key": sanitized_key,
                    "comp": db_now if deleted_ok else None,
                },
            )
