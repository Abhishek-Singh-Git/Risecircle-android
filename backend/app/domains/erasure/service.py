"""S64 account erasure preflight, reauthentication, atomic revocation, and idempotent cascade."""

from __future__ import annotations

import hashlib
import secrets
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.adapters.storage import StoragePort
from app.core.db.runtime import Database
from app.core.outbox.events import Event, enqueue
from app.core.security.context import Actor, scoped
from app.domains.erasure.wire import (
    DeletionImpactView,
    DeletionReceiptView,
    DeletionRequest,
    OwnedCircleBlockerView,
)
from app.domains.identity.security import verify_password

CASCADE_HANDLERS: tuple[str, ...] = (
    "sessions.revoke",
    "identity.scrub",
    "goals.purge",
    "social.purge",
    "competition.recompute",
    "rituals.cancel",
    "media_disputes.scrub",
)


def _digest_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


async def get_deletion_impact(
    db: Database,
    *,
    actor: Actor,
) -> DeletionImpactView:
    async with scoped(db, actor, "erasure.impact", actor.subject) as session:
        rows = (
            await session.execute(
                text("SELECT * FROM erasure.fetch_owned_circles(:pid)"),
                {"pid": actor.subject},
            )
        ).all()
        blockers = [
            OwnedCircleBlockerView(
                circle_id=UUID(str(r.circle_id)),
                name=str(r.name_display),
                member_count=int(r.member_count),
            )
            for r in rows
        ]
        return DeletionImpactView(can_delete=len(blockers) == 0, owned_circles=blockers)


async def request_account_deletion(
    db: Database,
    *,
    actor: Actor,
    body: DeletionRequest,
    now: datetime | None = None,
) -> DeletionReceiptView:
    ts = now or datetime.now(UTC)
    expires_at = ts + timedelta(days=7)
    raw_token = secrets.token_urlsafe(32)
    digest = _digest_token(raw_token)
    req_id = uuid4()

    async with scoped(db, actor, "erasure.request", actor.subject) as session:
        owned = (
            await session.execute(
                text("SELECT circle_id FROM erasure.fetch_owned_circles(:pid) LIMIT 1"),
                {"pid": actor.subject},
            )
        ).first()
        if owned is not None:
            raise HTTPException(status_code=409, detail="transfer_required")

        pw_hash = (
            await session.execute(
                text("SELECT erasure.fetch_user_password_hash(:pid)"),
                {"pid": actor.subject},
            )
        ).scalar_one_or_none()
        if not isinstance(pw_hash, str) or not await verify_password(pw_hash, body.password):
            raise HTTPException(status_code=401, detail="invalid_credentials")

        await session.execute(
            text("SELECT erasure.begin_deletion(:pid, :rid, :digest, :exp)"),
            {"pid": actor.subject, "rid": req_id, "digest": digest, "exp": expires_at},
        )
        await enqueue(
            session,
            Event(
                event_id=uuid4(),
                stream=actor.subject,
                seq=1,
                kind="erasure.cascade.requested",
                resource_id=req_id,
                version=1,
                occurred_at=ts,
            ),
            ("erasure.cascade.run",),
        )
        return DeletionReceiptView(
            request_id=req_id,
            receipt_token=raw_token,
            status="pending",
            completed_at=None,
            expires_at=expires_at,
        )


async def get_receipt_status(
    db: Database,
    *,
    receipt_token: str,
) -> DeletionReceiptView:
    if len(receipt_token) < 16 or len(receipt_token) > 128:
        raise HTTPException(status_code=404, detail="receipt_not_found")
    digest = _digest_token(receipt_token)
    async with db.transaction() as session:
        row = (
            await session.execute(
                text("SELECT * FROM erasure.fetch_receipt_status(:digest)"),
                {"digest": digest},
            )
        ).first()
        if row is None:
            raise HTTPException(status_code=404, detail="receipt_not_found")
        return DeletionReceiptView(
            request_id=UUID(str(row.request_id)),
            receipt_token=None,
            status=str(row.status),
            completed_at=row.completed_at,
            expires_at=row.expires_at,
        )


async def execute_erasure_cascade(
    session: AsyncSession,
    *,
    request_id: UUID,
    now: datetime | None = None,
    storage: StoragePort | None = None,
) -> str:
    """Execute idempotent cascade across all domains for an erasure request."""
    ts = now or datetime.now(UTC)
    await session.execute(text("SELECT set_config('rise.scope', 'worker:erasure', true)"))
    req = (
        await session.execute(
            text(
                "SELECT id, principal_id, status FROM erasure.erasure_requests "
                "WHERE id = :rid FOR UPDATE"
            ),
            {"rid": request_id},
        )
    ).first()
    if req is None:
        raise HTTPException(status_code=404, detail="erasure_request_not_found")
    if req.status == "completed":
        return "completed"

    pid = UUID(str(req.principal_id))
    await session.execute(
        text("UPDATE erasure.erasure_requests SET status = 'running' WHERE id = :rid"),
        {"rid": request_id},
    )

    for handler in CASCADE_HANDLERS:
        await session.execute(
            text(
                "INSERT INTO erasure.erasure_tasks (id, request_id, handler, status) "
                "VALUES (:id, :rid, :h, 'pending') "
                "ON CONFLICT (request_id, handler) DO NOTHING"
            ),
            {"id": uuid4(), "rid": request_id, "h": handler},
        )
        task = (
            await session.execute(
                text(
                    "SELECT id, status FROM erasure.erasure_tasks "
                    "WHERE request_id = :rid AND handler = :h FOR UPDATE"
                ),
                {"rid": request_id, "h": handler},
            )
        ).one()
        if task.status == "completed":
            continue
        object_keys: list[str] = []
        if storage is not None and handler == "media_disputes.scrub":
            intent_keys = (
                await session.execute(
                    text("SELECT object_key FROM media.media_intents WHERE owner_id = :pid"),
                    {"pid": pid},
                )
            ).scalars()
            asset_keys = (
                await session.execute(
                    text("SELECT sanitized_key FROM media.media_assets WHERE owner_id = :pid"),
                    {"pid": pid},
                )
            ).scalars()
            object_keys = [k for k in (*intent_keys, *asset_keys) if k]
        await session.execute(
            text("SELECT erasure.run_cascade_step(:pid, :h)"),
            {"pid": pid, "h": handler},
        )
        if storage is not None and object_keys:
            for key in object_keys:
                storage.delete_object(key=key)
        await session.execute(
            text(
                "UPDATE erasure.erasure_tasks "
                "SET status = 'completed', completed_at = :ts WHERE id = :tid"
            ),
            {"ts": ts, "tid": UUID(str(task.id))},
        )

    await session.execute(
        text(
            "UPDATE erasure.erasure_requests "
            "SET status = 'completed', completed_at = :ts WHERE id = :rid"
        ),
        {"ts": ts, "rid": request_id},
    )
    await session.execute(
        text(
            "INSERT INTO erasure.erasure_journal (id, request_id, event_kind, recorded_at) "
            "VALUES (:id, :rid, 'deletion_completed', :ts)"
        ),
        {"id": uuid4(), "rid": request_id, "ts": ts},
    )
    return "completed"
