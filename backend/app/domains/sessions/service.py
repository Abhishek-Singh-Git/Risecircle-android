"""Session issuance, rotation with reuse revocation, logout, and /me profile service."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID, uuid4

from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db.runtime import Database
from app.core.limits.service import RateLimited
from app.core.outbox.events import Event, enqueue
from app.core.security.context import Actor, SessionContext, scoped
from app.core.security.jwt import JwtKeySet
from app.domains.identity.security import normalize_email, verify_password
from app.domains.sessions.events import dispatch_session_invalidation
from app.domains.sessions.security import (
    generate_refresh_token,
    refresh_digest,
    refresh_hmac_key,
)
from app.domains.sessions.wire import (
    LoginRequest,
    MeProfileResponse,
    RefreshRequest,
    SessionTokensResponse,
)

# Valid Argon2id (64 MiB, t=3, p=1) dummy hash for constant-time unknown/inactive rejections.
_DUMMY_HASH = (
    "$argon2id$v=19$m=65536,t=3,p=1$AAAAAAAAAAAAAAAAAAAAAA$"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
)
_INVALIDATION_HANDLER = ("session.invalidate.fanout",)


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


async def _enqueue_invalidation(
    session: AsyncSession,
    principal_id: UUID,
    session_id: UUID,
) -> None:
    await enqueue(
        session,
        Event(
            event_id=uuid4(),
            stream=session_id,
            seq=1,
            kind="session.invalidated",
            resource_id=principal_id,
            version=1,
            occurred_at=datetime.now(UTC),
        ),
        _INVALIDATION_HANDLER,
    )


async def login(
    db: Database,
    payload: LoginRequest,
    *,
    keyset: JwtKeySet | None = None,
) -> SessionTokensResponse:
    email = normalize_email(payload.email)
    keys = keyset or JwtKeySet.from_env()
    refresh_hmac_key()

    async with db.transaction() as session:
        row = (
            await session.execute(
                text(
                    "SELECT principal_id, state, password_hash, locked_until "
                    "FROM sessions.login_lookup(:p_email)"
                ),
                {"p_email": email},
            )
        ).first()

    if row is None or row.state != "active":
        await verify_password(_DUMMY_HASH, payload.password)
        raise HTTPException(401)

    if row.locked_until is not None:
        remaining = max(1, int((row.locked_until - datetime.now(UTC)).total_seconds()))
        raise RateLimited(remaining)

    matched = await verify_password(row.password_hash, payload.password)
    if not matched:
        async with db.transaction() as session:
            locked_until = await session.scalar(
                text("SELECT sessions.record_login_failure(:p_principal)"),
                {"p_principal": row.principal_id},
            )
        if locked_until is not None:
            remaining = max(1, int((locked_until - datetime.now(UTC)).total_seconds()))
            raise RateLimited(remaining)
        raise HTTPException(401)

    session_id = uuid4()
    family_id = uuid4()
    token_id = uuid4()
    raw_refresh = generate_refresh_token()
    digest = refresh_digest(raw_refresh)

    try:
        async with db.transaction() as session:
            await session.execute(
                text(
                    "SELECT session_id, family_id, expires_at "
                    "FROM sessions.issue_session("
                    ":p_principal, :p_session_id, :p_family_id, :p_token_id, "
                    ":p_digest, :p_device_id)"
                ),
                {
                    "p_principal": row.principal_id,
                    "p_session_id": session_id,
                    "p_family_id": family_id,
                    "p_token_id": token_id,
                    "p_digest": digest,
                    "p_device_id": payload.device_id,
                },
            )
    except DBAPIError as exc:
        if getattr(exc.orig, "sqlstate", None) == "22023":
            raise HTTPException(401) from None
        raise

    access_token, expires_in = keys.issue_access(row.principal_id, session_id)
    return SessionTokensResponse(
        access_token=access_token,
        refresh_token=raw_refresh,
        expires_in=expires_in,
        session_id=session_id,
    )


async def refresh(
    db: Database,
    payload: RefreshRequest,
    *,
    keyset: JwtKeySet | None = None,
) -> SessionTokensResponse:
    keys = keyset or JwtKeySet.from_env()
    digest = refresh_digest(payload.refresh_token)
    new_token_id = uuid4()
    new_raw_refresh = generate_refresh_token()
    new_digest = refresh_digest(new_raw_refresh)

    # Transaction commits revocation on reuse/termination/expiry before raising 401.
    async with db.transaction() as session:
        row = (
            await session.execute(
                text(
                    "SELECT outcome, principal_id, session_id, family_id, expires_at, generation "
                    "FROM sessions.rotate_refresh(:p_digest, :p_new_id, :p_new_digest)"
                ),
                {
                    "p_digest": digest,
                    "p_new_id": new_token_id,
                    "p_new_digest": new_digest,
                },
            )
        ).one()

        if row.outcome == "reuse" and row.principal_id is not None and row.session_id is not None:
            await _bind_outbox_context(
                session, row.principal_id, "auth.refresh_reuse", row.session_id
            )
            await _enqueue_invalidation(session, row.principal_id, row.session_id)

    if row.outcome != "rotated":
        raise HTTPException(401)

    access_token, expires_in = keys.issue_access(row.principal_id, row.session_id)
    return SessionTokensResponse(
        access_token=access_token,
        refresh_token=new_raw_refresh,
        expires_in=expires_in,
        session_id=row.session_id,
    )


async def logout(db: Database, ctx: SessionContext) -> None:
    revoked = False
    async with scoped(db, ctx.actor, "auth.logout", ctx.session_id) as session:
        revoked = bool(
            await session.scalar(
                text("SELECT sessions.revoke_session(:p_principal, :p_session, 'logout')"),
                {"p_principal": ctx.actor.subject, "p_session": ctx.session_id},
            )
        )
        if revoked:
            await _enqueue_invalidation(session, ctx.actor.subject, ctx.session_id)
    if revoked:
        await dispatch_session_invalidation(ctx.actor.subject, ctx.session_id, "logout")


async def logout_all(db: Database, ctx: SessionContext) -> None:
    revoked_ids: list[UUID] = []
    async with scoped(db, ctx.actor, "auth.logout_all", ctx.actor.subject) as session:
        raw_ids = await session.scalar(
            text("SELECT sessions.revoke_all_sessions(:p_principal, 'logout_all')"),
            {"p_principal": ctx.actor.subject},
        )
        revoked_ids = list(raw_ids or [])
        for sid in revoked_ids:
            await _bind_outbox_context(session, ctx.actor.subject, "auth.logout_all", sid)
            await _enqueue_invalidation(session, ctx.actor.subject, sid)
    for sid in revoked_ids:
        await dispatch_session_invalidation(ctx.actor.subject, sid, "logout_all")


async def get_me(db: Database, actor: Actor) -> MeProfileResponse:
    async with scoped(db, actor, "me.read", actor.subject) as session:
        row = (
            await session.execute(
                text(
                    "SELECT id, email, display_name, zone, state, created_at "
                    "FROM sessions.get_me_profile(:p_principal)"
                ),
                {"p_principal": actor.subject},
            )
        ).first()
    if row is None:
        raise HTTPException(401)
    return MeProfileResponse(
        id=row.id,
        email=row.email,
        display_name=row.display_name,
        zone=row.zone,
        state=row.state,
        created_at=row.created_at,
    )
