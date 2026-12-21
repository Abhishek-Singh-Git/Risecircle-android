"""Service logic for S65 public web account-deletion workflow."""

from __future__ import annotations

import hmac
import re
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from urllib.parse import urlsplit
from uuid import UUID, uuid4

from fastapi import HTTPException, Request
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db.runtime import Database
from app.core.limits.ingress import Address
from app.core.limits.service import Action, Admission, Dimensions, RateLimited
from app.core.outbox.events import Event, enqueue
from app.domains.erasure.service import _digest_token
from app.domains.erasure.wire import DeletionReceiptView, OwnedCircleBlockerView
from app.domains.identity.security import normalize_email, otp_digest, otp_key

DELETION_GRANT_TTL_SECONDS = 300
CSRF_COOKIE_NAME = "rise_delete_csrf"
_OTP_PURPOSE = "account_deletion"
_OTP_HANDLER = ("email.deletion_otp.send",)
_CASCADE_HANDLER = ("erasure.cascade.run",)
_DELETION_OTP_ADDRESS_LIMIT = Action("erasure.web.address", seconds=3600, target=3)
_DELETION_VERIFY_FAIL_LIMIT = Action("erasure.web.verify_fail", seconds=900, target=5)
_OTP_CODE_RE = re.compile(r"^[0-9]{6}$")


@dataclass(frozen=True)
class VerifyOutcome:
    deletion_grant: str | None
    owned_circles: list[OwnedCircleBlockerView]


def generate_csrf_token() -> str:
    return secrets.token_urlsafe(32)


def deletion_grant_digest(grant: str) -> bytes:
    return hmac.digest(
        otp_key(),
        b"rise.deletion_grant.v1\0" + grant.encode("utf-8"),
        "sha256",
    )


def verify_csrf(request: Request, form_token: str) -> None:
    fetch_site = request.headers.get("sec-fetch-site", "").strip().lower()
    if fetch_site == "cross-site":
        raise HTTPException(403)
    host = request.headers.get("host", "").strip().lower()
    origin = request.headers.get("origin")
    if origin is not None:
        parsed = urlsplit(origin)
        if origin.strip().lower() == "null" or parsed.netloc.lower() != host:
            raise HTTPException(403)
    referer = request.headers.get("referer")
    if origin is None and referer is not None:
        parsed_ref = urlsplit(referer)
        if parsed_ref.netloc.lower() != host:
            raise HTTPException(403)

    cookie_values = request.cookies.get(CSRF_COOKIE_NAME, "")
    if (
        not cookie_values
        or not form_token
        or not 16 <= len(cookie_values) <= 128
        or not 16 <= len(form_token) <= 128
        or not hmac.compare_digest(cookie_values, form_token)
    ):
        raise HTTPException(403)


async def _bind_outbox_context(
    session: AsyncSession, actor_id: UUID, operation: str, scope: UUID
) -> None:
    await session.execute(
        text(
            "SELECT set_config('rise.actor', :actor, true),"
            "set_config('rise.operation', :operation, true),"
            "set_config('rise.scope', :scope, true),"
            "set_config('lock_timeout', '3s', true)"
        ),
        {"actor": str(actor_id), "operation": operation, "scope": str(scope)},
    )


async def request_web_deletion_otp(
    db: Database,
    admission: Admission,
    ip: Address,
    raw_email: str,
) -> str:
    email = normalize_email(raw_email)
    otp_key()
    await admission.limit(_DELETION_OTP_ADDRESS_LIMIT, Dimensions(None, ip, email))

    challenge_id = uuid4()
    async with db.transaction() as session:
        row = (
            await session.execute(
                text(
                    "SELECT principal_id, challenge_id, generation, outcome "
                    "FROM identity.request_deletion_otp(:p_email, :p_challenge_id)"
                ),
                {"p_email": email, "p_challenge_id": challenge_id},
            )
        ).one()
        if row.outcome == "issued" and row.principal_id is not None:
            await _bind_outbox_context(
                session, row.principal_id, "erasure.web.request", row.challenge_id
            )
            await enqueue(
                session,
                Event(
                    event_id=uuid4(),
                    stream=row.challenge_id,
                    seq=int(row.generation),
                    kind="identity.deletion_otp.requested",
                    resource_id=row.principal_id,
                    version=int(row.generation),
                    occurred_at=datetime.now(UTC),
                ),
                _OTP_HANDLER,
            )
    return email


async def verify_web_deletion_otp(
    db: Database,
    admission: Admission,
    ip: Address,
    raw_email: str,
    raw_code: str,
) -> VerifyOutcome:
    email = normalize_email(raw_email)
    code = raw_code.strip()
    key = otp_key()
    if not _OTP_CODE_RE.fullmatch(code):
        await admission.limit(_DELETION_VERIFY_FAIL_LIMIT, Dimensions(None, ip, email))
        raise HTTPException(401)

    async with db.transaction() as session:
        ctx = (
            await session.execute(
                text(
                    "SELECT principal_id, challenge_id, generation, is_active "
                    "FROM identity.deletion_challenge_context(:p_email)"
                ),
                {"p_email": email},
            )
        ).first()

    if ctx is None or not ctx.is_active:
        await admission.limit(_DELETION_VERIFY_FAIL_LIMIT, Dimensions(None, ip, email))
        otp_digest(key, _OTP_PURPOSE, uuid4(), 1, code)
        raise HTTPException(401)

    digest = otp_digest(key, _OTP_PURPOSE, ctx.principal_id, int(ctx.generation), code)
    raw_grant = secrets.token_urlsafe(32)
    grant_id = uuid4()
    g_digest = deletion_grant_digest(raw_grant)

    async with db.transaction() as session:
        row = (
            await session.execute(
                text(
                    "SELECT principal_id, outcome "
                    "FROM identity.verify_deletion_otp("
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
    if row.outcome != "verified" or row.principal_id is None:
        await admission.limit(_DELETION_VERIFY_FAIL_LIMIT, Dimensions(None, ip, email))
        raise HTTPException(401)

    # Reveal owned-circle blockers ONLY after proving inbox ownership via OTP.
    async with db.transaction() as session:
        owned_rows = (
            await session.execute(
                text("SELECT * FROM erasure.fetch_owned_circles(:pid)"),
                {"pid": row.principal_id},
            )
        ).all()
    blockers = [
        OwnedCircleBlockerView(
            circle_id=UUID(str(r.circle_id)),
            name=str(r.name_display),
            member_count=int(r.member_count),
        )
        for r in owned_rows
    ]
    if blockers:
        return VerifyOutcome(deletion_grant=None, owned_circles=blockers)
    return VerifyOutcome(deletion_grant=raw_grant, owned_circles=[])


async def confirm_web_deletion(
    db: Database,
    raw_grant: str,
    confirmed: str,
    *,
    now: datetime | None = None,
) -> tuple[DeletionReceiptView | None, list[OwnedCircleBlockerView]]:
    if confirmed != "yes":
        raise HTTPException(422)
    grant = raw_grant.strip()
    if len(grant) < 16 or len(grant) > 128:
        raise HTTPException(401)
    otp_key()
    g_digest = deletion_grant_digest(grant)
    ts = now or datetime.now(UTC)
    expires_at = ts + timedelta(days=7)
    raw_receipt = secrets.token_urlsafe(32)
    receipt_digest = _digest_token(raw_receipt)
    req_id = uuid4()

    async with db.transaction() as session:
        row = (
            await session.execute(
                text(
                    "SELECT principal_id, outcome "
                    "FROM erasure.confirm_web_deletion(:p_grant_digest, :p_req_id, "
                    ":p_receipt_digest, :p_expires)"
                ),
                {
                    "p_grant_digest": g_digest,
                    "p_req_id": req_id,
                    "p_receipt_digest": receipt_digest,
                    "p_expires": expires_at,
                },
            )
        ).one()
        if row.outcome == "transfer_required" and row.principal_id is not None:
            owned_rows = (
                await session.execute(
                    text("SELECT * FROM erasure.fetch_owned_circles(:pid)"),
                    {"pid": row.principal_id},
                )
            ).all()
            blockers = [
                OwnedCircleBlockerView(
                    circle_id=UUID(str(r.circle_id)),
                    name=str(r.name_display),
                    member_count=int(r.member_count),
                )
                for r in owned_rows
            ]
            return None, blockers
        if row.outcome != "accepted" or row.principal_id is None:
            raise HTTPException(401)

        await _bind_outbox_context(
            session, row.principal_id, "erasure.web.confirm", row.principal_id
        )
        await enqueue(
            session,
            Event(
                event_id=uuid4(),
                stream=row.principal_id,
                seq=1,
                kind="erasure.cascade.requested",
                resource_id=req_id,
                version=1,
                occurred_at=ts,
            ),
            _CASCADE_HANDLER,
        )

    return (
        DeletionReceiptView(
            request_id=req_id,
            receipt_token=raw_receipt,
            status="pending",
            completed_at=None,
            expires_at=expires_at,
        ),
        [],
    )
