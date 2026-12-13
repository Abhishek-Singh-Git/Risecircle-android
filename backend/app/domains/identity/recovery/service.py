"""Password recovery service: generic request, atomic OTP->grant, credential reset + revocation."""

from __future__ import annotations

import hmac
import secrets
from datetime import UTC, datetime
from uuid import UUID, uuid4

from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db.runtime import Database
from app.core.limits.ingress import Address
from app.core.limits.service import Action, Admission, Dimensions, RateLimited
from app.core.outbox.events import Event, enqueue
from app.domains.identity.recovery.wire import (
    PasswordResetConfirmRequest,
    PasswordResetRequest,
    PasswordResetVerifyRequest,
    ResetGrantResponse,
)
from app.domains.identity.security import (
    hash_password,
    normalize_email,
    otp_digest,
    otp_key,
    validate_password,
)
from app.domains.sessions.events import dispatch_session_invalidation

RESET_GRANT_TTL_SECONDS = 300
_RESET_OTP_ADDRESS_LIMIT = Action("auth.password.address", seconds=3600, target=3)
_RESET_VERIFY_FAIL_LIMIT = Action("auth.password.verify_fail", seconds=900, target=5)
_RESET_OTP_HANDLER = ("email.reset_otp.send",)
_SESSION_INVALIDATION_HANDLER = ("session.invalidate.fanout",)


def generate_reset_grant() -> str:
    return secrets.token_urlsafe(32)


def reset_grant_digest(grant: str) -> bytes:
    return hmac.digest(
        otp_key(),
        b"rise.reset_grant.v1\0" + grant.encode("utf-8"),
        "sha256",
    )


async def _bind_outbox_context(
    session: AsyncSession, actor_id: UUID, operation: str, scope: UUID
) -> None:
    await session.execute(
        text("""
        SELECT set_config('rise.actor', :actor, true),
               set_config('rise.operation', :operation, true),
               set_config('rise.scope', :scope, true),
               set_config('lock_timeout', '3s', true)
    """),
        {"actor": str(actor_id), "operation": operation, "scope": str(scope)},
    )


async def request_reset(
    db: Database,
    admission: Admission,
    ip: Address,
    payload: PasswordResetRequest,
) -> None:
    email = normalize_email(payload.email)
    otp_key()
    await admission.limit(_RESET_OTP_ADDRESS_LIMIT, Dimensions(None, ip, email))

    challenge_id = uuid4()
    async with db.transaction() as session:
        row = (
            await session.execute(
                text(
                    "SELECT principal_id, challenge_id, generation, outcome "
                    "FROM identity.request_password_reset(:p_email, :p_challenge_id)"
                ),
                {"p_email": email, "p_challenge_id": challenge_id},
            )
        ).one()
        if row.outcome == "issued" and row.principal_id is not None:
            await _bind_outbox_context(
                session, row.principal_id, "identity.password.request", row.challenge_id
            )
            await enqueue(
                session,
                Event(
                    event_id=uuid4(),
                    stream=row.challenge_id,
                    seq=int(row.generation),
                    kind="identity.reset_otp.requested",
                    resource_id=row.principal_id,
                    version=int(row.generation),
                    occurred_at=datetime.now(UTC),
                ),
                _RESET_OTP_HANDLER,
            )


async def verify_reset_otp(
    db: Database,
    admission: Admission,
    ip: Address,
    payload: PasswordResetVerifyRequest,
) -> ResetGrantResponse:
    email = normalize_email(payload.email)
    key = otp_key()

    async with db.transaction() as session:
        ctx = (
            await session.execute(
                text(
                    "SELECT principal_id, challenge_id, generation, is_active "
                    "FROM identity.reset_challenge_context(:p_email)"
                ),
                {"p_email": email},
            )
        ).first()

    if ctx is None or not ctx.is_active:
        await admission.limit(_RESET_VERIFY_FAIL_LIMIT, Dimensions(None, ip, email))
        otp_digest(key, "password_reset", uuid4(), 1, payload.code)
        raise HTTPException(401)

    digest = otp_digest(key, "password_reset", ctx.principal_id, int(ctx.generation), payload.code)
    raw_grant = generate_reset_grant()
    grant_id = uuid4()
    g_digest = reset_grant_digest(raw_grant)

    async with db.transaction() as session:
        row = (
            await session.execute(
                text(
                    "SELECT principal_id, outcome "
                    "FROM identity.verify_password_reset_otp("
                    ":p_email, :p_code_digest, :p_grant_id, :p_grant_digest)"
                ),
                {
                    "p_email": email,
                    "p_code_digest": digest,
                    "p_grant_id": grant_id,
                    "p_grant_digest": g_digest,
                },
            )
        ).one()

    if row.outcome == "locked":
        raise RateLimited(900)
    if row.outcome != "verified":
        await admission.limit(_RESET_VERIFY_FAIL_LIMIT, Dimensions(None, ip, email))
        raise HTTPException(401)

    return ResetGrantResponse(reset_grant=raw_grant, expires_in=RESET_GRANT_TTL_SECONDS)


async def confirm_reset(db: Database, payload: PasswordResetConfirmRequest) -> None:
    validate_password(payload.new_password)
    otp_key()
    g_digest = reset_grant_digest(payload.reset_grant)
    pw_hash = await hash_password(payload.new_password)

    principal_id: UUID | None = None
    revoked_ids: list[UUID] = []
    async with db.transaction() as session:
        row = (
            await session.execute(
                text(
                    "SELECT principal_id, new_version, revoked_session_ids, outcome "
                    "FROM identity.confirm_password_reset(:p_grant_digest, :p_password_hash)"
                ),
                {"p_grant_digest": g_digest, "p_password_hash": pw_hash},
            )
        ).one()
        if row.outcome != "reset" or row.principal_id is None:
            raise HTTPException(401)
        principal_id = row.principal_id
        revoked_ids = list(row.revoked_session_ids or [])
        for sid in revoked_ids:
            await _bind_outbox_context(session, principal_id, "identity.password.confirm", sid)
            await enqueue(
                session,
                Event(
                    event_id=uuid4(),
                    stream=sid,
                    seq=1,
                    kind="session.invalidated",
                    resource_id=principal_id,
                    version=1,
                    occurred_at=datetime.now(UTC),
                ),
                _SESSION_INVALIDATION_HANDLER,
            )

    if principal_id is not None:
        for sid in revoked_ids:
            await dispatch_session_invalidation(principal_id, sid, "password_reset")
