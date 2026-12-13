"""Circles & pending join-request services with Argon2id invite secrets and RLS."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID, uuid4

from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db.runtime import Database
from app.core.idempotency.guard import mutate
from app.core.security.context import Actor, scoped
from app.domains.circles.security import (
    hash_invite_secret,
    normalize_circle_name,
    verify_invite_secret,
)
from app.domains.circles.wire import (
    CircleCreateRequest,
    CircleListResponse,
    CircleView,
    JoinRequestCreateRequest,
    JoinRequestListResponse,
    JoinRequestView,
    RotateSecretRequest,
    RotateSecretResponse,
)
from app.domains.safety.registry import ResolvedTarget, register_target_resolver

_DUMMY_HASH = (
    "$argon2id$v=19$m=65536,t=3,p=1$AAAAAAAAAAAAAAAAAAAAAA$"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
)
_CACHED_DUMMY: str | None = None


async def _dummy_hash() -> str:
    global _CACHED_DUMMY
    if _CACHED_DUMMY is None:
        _CACHED_DUMMY = await hash_invite_secret("rise-dummy-invite-secret-constant-time")
    return _CACHED_DUMMY


async def _resolve_circle_target(
    session: AsyncSession,
    reporter_id: UUID,
    target_id: UUID,
) -> ResolvedTarget | None:
    row = (
        await session.execute(
            text("SELECT id, leader_id FROM circles.get_circle_for_member(:p_cid, :p_actor)"),
            {"p_cid": target_id, "p_actor": reporter_id},
        )
    ).first()
    if row is None:
        return None
    return ResolvedTarget(kind="circle", target_id=row.id, owner_id=row.leader_id)


def register_circle_safety() -> None:
    register_target_resolver("circle", _resolve_circle_target)


def _to_circle_view(row: object) -> CircleView:
    return CircleView(
        id=row.id,  # type: ignore[attr-defined]
        name=str(row.name_display),  # type: ignore[attr-defined]
        capacity=int(row.capacity),  # type: ignore[attr-defined]
        invite_generation=int(row.invite_generation),  # type: ignore[attr-defined]
        leader_id=row.leader_id,  # type: ignore[attr-defined]
        role=str(row.role),  # type: ignore[attr-defined]
        member_count=int(row.member_count),  # type: ignore[attr-defined]
        version=int(row.version),  # type: ignore[attr-defined]
        created_at=row.created_at,  # type: ignore[attr-defined]
    )


async def create_circle(
    db: Database,
    *,
    actor: Actor,
    idempotency_key: UUID,
    idempotency_secret: bytes,
    payload: CircleCreateRequest,
) -> CircleView:
    display, normalized = normalize_circle_name(payload.name)
    secret_hash = await hash_invite_secret(payload.password)
    circle_id = uuid4()

    async def _policy(session: AsyncSession, existing_id: UUID | None) -> bool:
        return True

    async def _effect(session: AsyncSession) -> UUID:
        row = (
            await session.execute(
                text(
                    "SELECT created_id, conflict FROM circles.create_circle("
                    ":p_cid, :p_mid, :p_actor, :p_display, :p_norm, :p_cap, :p_hash)"
                ),
                {
                    "p_cid": circle_id,
                    "p_mid": uuid4(),
                    "p_actor": actor.subject,
                    "p_display": display,
                    "p_norm": normalized,
                    "p_cap": payload.capacity,
                    "p_hash": secret_hash,
                },
            )
        ).one()
        if bool(row.conflict):
            raise HTTPException(409)
        return UUID(str(row.created_id))

    resolved_id = await mutate(
        db,
        actor,
        "circles.create",
        actor.subject,
        idempotency_key,
        payload,
        idempotency_secret,
        _policy,
        _effect,
    )
    return await get_circle(db, actor=actor, circle_id=resolved_id)


async def list_circles(db: Database, *, actor: Actor) -> CircleListResponse:
    async with scoped(db, actor, "circles.list", actor.subject) as session:
        rows = (
            await session.execute(
                text(
                    "SELECT id, name_display, capacity, invite_generation, leader_id, "
                    "role, member_count, version, created_at "
                    "FROM circles.list_circles_for_member(:p_actor)"
                ),
                {"p_actor": actor.subject},
            )
        ).all()
    return CircleListResponse(
        items=[_to_circle_view(r) for r in rows],
        next_cursor=None,
        server_time=datetime.now(UTC),
    )


async def get_circle(db: Database, *, actor: Actor, circle_id: UUID) -> CircleView:
    async with scoped(db, actor, "circles.read", circle_id) as session:
        row = (
            await session.execute(
                text(
                    "SELECT id, name_display, capacity, invite_generation, leader_id, "
                    "role, member_count, version, created_at "
                    "FROM circles.get_circle_for_member(:p_cid, :p_actor)"
                ),
                {"p_cid": circle_id, "p_actor": actor.subject},
            )
        ).first()
    if row is None:
        raise HTTPException(404)
    return _to_circle_view(row)


async def create_join_request(
    db: Database,
    *,
    actor: Actor,
    idempotency_key: UUID,
    idempotency_secret: bytes,
    payload: JoinRequestCreateRequest,
) -> JoinRequestView:
    _, normalized = normalize_circle_name(payload.name)

    # Pre-check normalized circle lookup & Argon2id outside mutation write.
    async with scoped(db, actor, "circles.join.lookup", actor.subject) as session:
        lookup = (
            await session.execute(
                text(
                    "SELECT circle_id, invite_secret_hash, invite_generation, "
                    "leader_id, already_member, blocked "
                    "FROM circles.lookup_for_join(:p_norm, :p_actor)"
                ),
                {"p_norm": normalized, "p_actor": actor.subject},
            )
        ).first()

    target_hash = str(lookup.invite_secret_hash) if lookup is not None else await _dummy_hash()
    secret_ok = await verify_invite_secret(payload.password, target_hash)
    if lookup is None or not secret_ok or bool(lookup.blocked):
        raise HTTPException(401)
    if bool(lookup.already_member):
        raise HTTPException(409)

    circle_id = UUID(str(lookup.circle_id))
    invite_gen = int(lookup.invite_generation)
    req_id = uuid4()

    async def _policy(session: AsyncSession, existing_id: UUID | None) -> bool:
        return True

    async def _effect(session: AsyncSession) -> UUID:
        row = (
            await session.execute(
                text(
                    "SELECT request_id, conflict FROM circles.create_join_request("
                    ":p_rid, :p_cid, :p_actor, :p_gen)"
                ),
                {
                    "p_rid": req_id,
                    "p_cid": circle_id,
                    "p_actor": actor.subject,
                    "p_gen": invite_gen,
                },
            )
        ).one()
        if bool(row.conflict):
            raise HTTPException(409)
        return UUID(str(row.request_id))

    resolved_id = await mutate(
        db,
        actor,
        "circles.join_request.create",
        actor.subject,
        idempotency_key,
        payload,
        idempotency_secret,
        _policy,
        _effect,
    )
    async with scoped(db, actor, "circles.join_request.read", actor.subject) as session:
        row = (
            await session.execute(
                text(
                    "SELECT id, circle_id, status, invite_generation, expires_at, created_at "
                    "FROM circles.get_own_join_request(:p_rid, :p_actor)"
                ),
                {"p_rid": resolved_id, "p_actor": actor.subject},
            )
        ).one()
    return JoinRequestView(
        id=row.id,
        circle_id=row.circle_id,
        status=str(row.status),
        invite_generation=int(row.invite_generation),
        expires_at=row.expires_at,
        created_at=row.created_at,
    )


async def list_my_join_requests(db: Database, *, actor: Actor) -> JoinRequestListResponse:
    async with scoped(db, actor, "circles.join_request.list", actor.subject) as session:
        rows = (
            await session.execute(
                text(
                    "SELECT id, circle_id, status, invite_generation, expires_at, created_at "
                    "FROM circles.list_own_join_requests(:p_actor)"
                ),
                {"p_actor": actor.subject},
            )
        ).all()
    return JoinRequestListResponse(
        items=[
            JoinRequestView(
                id=r.id,
                circle_id=r.circle_id,
                status=str(r.status),
                invite_generation=int(r.invite_generation),
                expires_at=r.expires_at,
                created_at=r.created_at,
            )
            for r in rows
        ],
        next_cursor=None,
        server_time=datetime.now(UTC),
    )


async def withdraw_join_request(db: Database, *, actor: Actor, request_id: UUID) -> None:
    async with scoped(db, actor, "circles.join_request.withdraw", request_id) as session:
        withdrawn = (
            await session.execute(
                text("SELECT circles.withdraw_join_request(:p_rid, :p_actor)"),
                {"p_rid": request_id, "p_actor": actor.subject},
            )
        ).scalar_one()
    if not bool(withdrawn):
        raise HTTPException(404)


async def rotate_circle_secret(
    db: Database,
    *,
    actor: Actor,
    circle_id: UUID,
    idempotency_key: UUID,
    idempotency_secret: bytes,
    payload: RotateSecretRequest,
) -> RotateSecretResponse:
    new_hash = await hash_invite_secret(payload.password)
    holder: dict[str, int] = {}

    async def _policy(session: AsyncSession, existing_id: UUID | None) -> bool:
        return True

    async def _effect(session: AsyncSession) -> UUID:
        row = (
            await session.execute(
                text(
                    "SELECT updated, invite_generation, version, cancelled_requests "
                    "FROM circles.rotate_invite_secret(:p_cid, :p_actor, :p_hash)"
                ),
                {"p_cid": circle_id, "p_actor": actor.subject, "p_hash": new_hash},
            )
        ).one()
        if not bool(row.updated):
            raise HTTPException(404)
        holder["invite_generation"] = int(row.invite_generation)
        holder["version"] = int(row.version)
        holder["cancelled_requests"] = int(row.cancelled_requests)
        return circle_id

    await mutate(
        db,
        actor,
        "circles.rotate_secret",
        circle_id,
        idempotency_key,
        payload,
        idempotency_secret,
        _policy,
        _effect,
    )
    if "invite_generation" in holder:
        return RotateSecretResponse(
            circle_id=circle_id,
            invite_generation=holder["invite_generation"],
            version=holder["version"],
            cancelled_requests=holder["cancelled_requests"],
        )

    circle = await get_circle(db, actor=actor, circle_id=circle_id)
    return RotateSecretResponse(
        circle_id=circle_id,
        invite_generation=circle.invite_generation,
        version=circle.version,
        cancelled_requests=0,
    )
