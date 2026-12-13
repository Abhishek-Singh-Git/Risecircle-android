"""Identity registration, OTP resend, and email verification service."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID, uuid4

from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db.runtime import Database
from app.core.limits.ingress import Address
from app.core.limits.service import Action, Admission, Dimensions, RateLimited
from app.core.outbox.events import Event, enqueue
from app.domains.identity.security import (
    hash_password,
    normalize_email,
    otp_digest,
    otp_key,
    validate_zone,
)
from app.domains.identity.wire import OtpSendRequest, RegisterRequest, VerifyRequest

_OTP_ADDRESS_LIMIT = Action("auth.otp.address", seconds=3600, target=3)
_OTP_HANDLER = ("email.otp.send",)


async def _bind_outbox_context(session: AsyncSession, principal_id: UUID, operation: str) -> None:
    await session.execute(
        text(
            "SELECT set_config('rise.actor',:actor,true),"
            "set_config('rise.operation',:op,true),"
            "set_config('rise.scope',:scope,true)"
        ),
        {"actor": str(principal_id), "op": operation, "scope": str(principal_id)},
    )


async def register_account(
    db: Database,
    admission: Admission,
    ip: Address,
    payload: RegisterRequest,
    idempotency_key: UUID,
) -> None:
    del idempotency_key
    email = normalize_email(payload.email)
    zone = validate_zone(payload.zone)
    otp_key()
    await admission.limit(_OTP_ADDRESS_LIMIT, Dimensions(None, ip, email))
    pw_hash = await hash_password(payload.password)

    new_principal = uuid4()
    new_terms_id = uuid4()
    new_challenge = uuid4()

    async with db.transaction() as session:
        row = (
            await session.execute(
                text(
                    "SELECT principal_id, challenge_id, generation, outcome "
                    "FROM identity.register_pending("
                    ":p_principal,:p_email,:p_password_hash,:p_display_name,"
                    ":p_zone,:p_terms_id,:p_terms_version,:p_challenge_id)"
                ),
                {
                    "p_principal": new_principal,
                    "p_email": email,
                    "p_password_hash": pw_hash,
                    "p_display_name": payload.display_name,
                    "p_zone": zone,
                    "p_terms_id": new_terms_id,
                    "p_terms_version": payload.terms_version,
                    "p_challenge_id": new_challenge,
                },
            )
        ).one()
        if row.outcome in {"created", "resent"}:
            await _bind_outbox_context(session, row.principal_id, "identity.register")
            await enqueue(
                session,
                Event(
                    event_id=uuid4(),
                    stream=row.principal_id,
                    seq=int(row.generation),
                    kind="identity.otp.requested",
                    resource_id=row.challenge_id,
                    version=int(row.generation),
                    occurred_at=datetime.now(UTC),
                ),
                _OTP_HANDLER,
            )


async def send_otp(
    db: Database,
    admission: Admission,
    ip: Address,
    payload: OtpSendRequest,
) -> None:
    email = normalize_email(payload.email)
    otp_key()
    await admission.limit(_OTP_ADDRESS_LIMIT, Dimensions(None, ip, email))

    async with db.transaction() as session:
        row = (
            await session.execute(
                text(
                    "SELECT principal_id, challenge_id, generation, outcome "
                    "FROM identity.request_otp(:p_email,:p_purpose)"
                ),
                {"p_email": email, "p_purpose": payload.purpose},
            )
        ).one()
        if row.outcome == "issued":
            await _bind_outbox_context(session, row.principal_id, "identity.otp.send")
            await enqueue(
                session,
                Event(
                    event_id=uuid4(),
                    stream=row.principal_id,
                    seq=int(row.generation),
                    kind="identity.otp.requested",
                    resource_id=row.challenge_id,
                    version=int(row.generation),
                    occurred_at=datetime.now(UTC),
                ),
                _OTP_HANDLER,
            )


async def verify_otp(db: Database, payload: VerifyRequest) -> None:
    email = normalize_email(payload.email)
    key = otp_key()

    async with db.transaction() as session:
        ctx = (
            await session.execute(
                text(
                    "SELECT principal_id, generation "
                    "FROM identity.challenge_context(:p_email,:p_purpose)"
                ),
                {"p_email": email, "p_purpose": "register_verify"},
            )
        ).one_or_none()
        digest = (
            otp_digest(key, "register_verify", ctx.principal_id, int(ctx.generation), payload.code)
            if ctx is not None
            else b"\x00" * 32
        )
        result = (
            await session.execute(
                text(
                    "SELECT verified, reason, principal_id "
                    "FROM identity.verify_otp(:p_email,:p_purpose,:p_digest)"
                ),
                {"p_email": email, "p_purpose": "register_verify", "p_digest": digest},
            )
        ).one()

    if result.verified:
        return
    if result.reason == "locked":
        raise RateLimited(60)
    raise HTTPException(401)
