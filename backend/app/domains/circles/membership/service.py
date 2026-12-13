"""Serialized circle admission, exit, transfer, and disband services."""

from __future__ import annotations

import time
from datetime import UTC, datetime
from uuid import UUID, uuid4

from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.authorization.circles import require_active_member, require_leader
from app.core.db.runtime import Database
from app.core.idempotency.guard import mutate
from app.core.outbox.events import Event, enqueue
from app.core.security.context import Actor, scoped
from app.domains.circles.membership.wire import (
    CircleJoinRequestItem,
    CircleJoinRequestListResponse,
    JoinDecisionRequest,
    JoinDecisionResponse,
    MemberListResponse,
    MembershipMutationResponse,
    MemberView,
    RemoveMemberRequest,
    TransferListResponse,
    TransferOfferRequest,
    TransferOfferView,
)
from app.jobs.registry import EVENTS


async def list_members(
    db: Database,
    *,
    actor: Actor,
    circle_id: UUID,
) -> MemberListResponse:
    async with scoped(db, actor, "circles.members.list", circle_id) as session:
        await require_active_member(session, circle_id, actor.subject)
        rows = (
            await session.execute(
                text(
                    "SELECT principal_id, display_name, role, joined_at "
                    "FROM circles.list_members(:p_cid, :p_actor)"
                ),
                {"p_cid": circle_id, "p_actor": actor.subject},
            )
        ).all()
    return MemberListResponse(
        items=[
            MemberView(
                principal_id=r.principal_id,
                display_name=str(r.display_name),
                role=str(r.role),
                joined_at=r.joined_at,
            )
            for r in rows
        ],
        next_cursor=None,
        server_time=datetime.now(UTC),
    )


async def list_circle_requests(
    db: Database,
    *,
    actor: Actor,
    circle_id: UUID,
) -> CircleJoinRequestListResponse:
    async with scoped(db, actor, "circles.requests.list", circle_id) as session:
        await require_leader(session, circle_id, actor.subject)
        rows = (
            await session.execute(
                text(
                    "SELECT id, requester_id, display_name, status, invite_generation, "
                    "expires_at, created_at FROM circles.list_circle_requests(:p_cid)"
                ),
                {"p_cid": circle_id},
            )
        ).all()
    return CircleJoinRequestListResponse(
        items=[
            CircleJoinRequestItem(
                id=r.id,
                requester_id=r.requester_id,
                display_name=str(r.display_name),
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


async def decide_join_request(
    db: Database,
    *,
    actor: Actor,
    request_id: UUID,
    idempotency_key: UUID,
    idempotency_secret: bytes,
    payload: JoinDecisionRequest,
) -> JoinDecisionResponse:
    holder: dict[str, object] = {}

    async def _policy(session: AsyncSession, existing_id: UUID | None) -> bool:
        return True

    async def _effect(session: AsyncSession) -> UUID:
        row = (
            await session.execute(
                text(
                    "SELECT outcome, circle_id, new_status, version "
                    "FROM circles.decide_join_request(:p_rid, :p_actor, :p_decision, :p_mid)"
                ),
                {
                    "p_rid": request_id,
                    "p_actor": actor.subject,
                    "p_decision": payload.decision,
                    "p_mid": uuid4(),
                },
            )
        ).one()
        outcome = str(row.outcome)
        if outcome == "not_found":
            raise HTTPException(404)
        if outcome == "forbidden":
            raise HTTPException(403)
        if outcome in {"capacity_full", "not_pending", "blocked"}:
            raise HTTPException(409)
        holder["circle_id"] = row.circle_id
        holder["status"] = str(row.new_status)
        holder["version"] = int(row.version)
        return request_id

    await mutate(
        db,
        actor,
        "circles.join_request.decide",
        request_id,
        idempotency_key,
        payload,
        idempotency_secret,
        _policy,
        _effect,
    )
    if "circle_id" in holder:
        return JoinDecisionResponse(
            request_id=request_id,
            circle_id=UUID(str(holder["circle_id"])),
            status=str(holder["status"]),
            version=int(str(holder["version"])),
        )
    async with scoped(db, actor, "circles.join_request.decide.read", request_id) as session:
        row = (
            await session.execute(
                text(
                    "SELECT jr.circle_id, jr.status, c.version "
                    "FROM circles.get_decided_request(:p_rid) jr "
                    "JOIN (SELECT 1) x ON true "
                    "LEFT JOIN circles.get_circle_for_member(jr.circle_id, :p_actor) c ON true"
                ),
                {"p_rid": request_id, "p_actor": actor.subject},
            )
        ).one()
    return JoinDecisionResponse(
        request_id=request_id,
        circle_id=row.circle_id,
        status=str(row.status),
        version=int(row.version or 1),
    )


async def leave_circle(
    db: Database,
    *,
    actor: Actor,
    circle_id: UUID,
    idempotency_key: UUID,
    idempotency_secret: bytes,
) -> MembershipMutationResponse:
    holder: dict[str, object] = {}

    async def _policy(session: AsyncSession, existing_id: UUID | None) -> bool:
        return True

    async def _effect(session: AsyncSession) -> UUID:
        row = (
            await session.execute(
                text(
                    "SELECT outcome, version FROM circles.exit_member("
                    ":p_cid, :p_actor, :p_target, 'leave')"
                ),
                {"p_cid": circle_id, "p_actor": actor.subject, "p_target": actor.subject},
            )
        ).one()
        outcome = str(row.outcome)
        if outcome == "not_member":
            raise HTTPException(404)
        if outcome == "owner_must_transfer_or_disband":
            raise HTTPException(409)
        holder["version"] = int(row.version)
        await enqueue(
            session,
            Event(
                event_id=uuid4(),
                stream=circle_id,
                seq=time.time_ns() // 1000,
                kind="circles.membership.revoked",
                resource_id=actor.subject,
                version=int(row.version),
                occurred_at=datetime.now(UTC),
            ),
            EVENTS["circles.membership.revoked"],
        )
        return circle_id

    await mutate(
        db,
        actor,
        "circles.leave",
        circle_id,
        idempotency_key,
        MembershipMutationResponse(circle_id=circle_id, status="left", version=1),
        idempotency_secret,
        _policy,
        _effect,
    )
    return MembershipMutationResponse(
        circle_id=circle_id,
        status="left",
        version=int(str(holder.get("version", 1))),
    )


async def remove_member(
    db: Database,
    *,
    actor: Actor,
    circle_id: UUID,
    idempotency_key: UUID,
    idempotency_secret: bytes,
    payload: RemoveMemberRequest,
) -> MembershipMutationResponse:
    target_id = UUID(payload.member_id)
    holder: dict[str, object] = {}

    async def _policy(session: AsyncSession, existing_id: UUID | None) -> bool:
        return True

    async def _effect(session: AsyncSession) -> UUID:
        row = (
            await session.execute(
                text(
                    "SELECT outcome, version FROM circles.exit_member("
                    ":p_cid, :p_actor, :p_target, 'removed')"
                ),
                {"p_cid": circle_id, "p_actor": actor.subject, "p_target": target_id},
            )
        ).one()
        outcome = str(row.outcome)
        if outcome == "not_member":
            raise HTTPException(404)
        if outcome == "forbidden":
            raise HTTPException(403)
        if outcome == "owner_must_transfer_or_disband":
            raise HTTPException(409)
        holder["version"] = int(row.version)
        await enqueue(
            session,
            Event(
                event_id=uuid4(),
                stream=circle_id,
                seq=time.time_ns() // 1000,
                kind="circles.membership.revoked",
                resource_id=target_id,
                version=int(row.version),
                occurred_at=datetime.now(UTC),
            ),
            EVENTS["circles.membership.revoked"],
        )
        return target_id

    await mutate(
        db,
        actor,
        "circles.remove",
        circle_id,
        idempotency_key,
        payload,
        idempotency_secret,
        _policy,
        _effect,
    )
    return MembershipMutationResponse(
        circle_id=circle_id,
        status="removed",
        version=int(str(holder.get("version", 1))),
    )


async def offer_transfer(
    db: Database,
    *,
    actor: Actor,
    circle_id: UUID,
    idempotency_key: UUID,
    idempotency_secret: bytes,
    payload: TransferOfferRequest,
) -> TransferOfferView:
    successor_id = UUID(payload.successor_id)
    offer_id = uuid4()
    holder: dict[str, object] = {}

    async def _policy(session: AsyncSession, existing_id: UUID | None) -> bool:
        return True

    async def _effect(session: AsyncSession) -> UUID:
        row = (
            await session.execute(
                text(
                    "SELECT outcome, offer_id, expires_at, created_at "
                    "FROM circles.offer_transfer(:p_cid, :p_actor, :p_succ, :p_oid)"
                ),
                {
                    "p_cid": circle_id,
                    "p_actor": actor.subject,
                    "p_succ": successor_id,
                    "p_oid": offer_id,
                },
            )
        ).one()
        outcome = str(row.outcome)
        if outcome == "not_found":
            raise HTTPException(404)
        if outcome == "forbidden":
            raise HTTPException(403)
        if outcome in {"invalid_successor", "blocked"}:
            raise HTTPException(409)
        holder["offer_id"] = row.offer_id
        holder["expires_at"] = row.expires_at
        holder["created_at"] = row.created_at
        return UUID(str(row.offer_id))

    resolved_id = await mutate(
        db,
        actor,
        "circles.transfer.offer",
        circle_id,
        idempotency_key,
        payload,
        idempotency_secret,
        _policy,
        _effect,
    )
    if "offer_id" in holder:
        return TransferOfferView(
            id=UUID(str(holder["offer_id"])),
            circle_id=circle_id,
            from_leader_id=actor.subject,
            successor_id=successor_id,
            status="pending",
            expires_at=holder["expires_at"],  # type: ignore[arg-type]
            created_at=holder["created_at"],  # type: ignore[arg-type]
        )
    async with scoped(db, actor, "circles.transfer.read", circle_id) as session:
        row = (
            await session.execute(
                text(
                    "SELECT id, circle_id, from_leader_id, successor_id, "
                    "status, expires_at, created_at "
                    "FROM circles.get_transfer_offer(:p_oid, :p_actor)"
                ),
                {"p_oid": resolved_id, "p_actor": actor.subject},
            )
        ).one()
    return TransferOfferView(
        id=row.id,
        circle_id=row.circle_id,
        from_leader_id=row.from_leader_id,
        successor_id=row.successor_id,
        status=str(row.status),
        expires_at=row.expires_at,
        created_at=row.created_at,
    )


async def accept_transfer(
    db: Database,
    *,
    actor: Actor,
    offer_id: UUID,
    idempotency_key: UUID,
    idempotency_secret: bytes,
) -> MembershipMutationResponse:
    holder: dict[str, object] = {}

    async def _policy(session: AsyncSession, existing_id: UUID | None) -> bool:
        return True

    async def _effect(session: AsyncSession) -> UUID:
        row = (
            await session.execute(
                text(
                    "SELECT outcome, circle_id, version "
                    "FROM circles.accept_transfer(:p_oid, :p_actor)"
                ),
                {"p_oid": offer_id, "p_actor": actor.subject},
            )
        ).one()
        outcome = str(row.outcome)
        if outcome == "not_found":
            raise HTTPException(404)
        if outcome == "forbidden":
            raise HTTPException(403)
        if outcome in {"expired", "not_pending", "not_member"}:
            raise HTTPException(409)
        holder["circle_id"] = row.circle_id
        holder["version"] = int(row.version)
        return UUID(str(row.circle_id))

    resolved_cid = await mutate(
        db,
        actor,
        "circles.transfer.accept",
        offer_id,
        idempotency_key,
        MembershipMutationResponse(circle_id=offer_id, status="accepted", version=1),
        idempotency_secret,
        _policy,
        _effect,
    )
    return MembershipMutationResponse(
        circle_id=UUID(str(holder.get("circle_id", resolved_cid))),
        status="accepted",
        version=int(str(holder.get("version", 1))),
    )


async def list_my_transfers(db: Database, *, actor: Actor) -> TransferListResponse:
    async with scoped(db, actor, "circles.transfers.list", actor.subject) as session:
        rows = (
            await session.execute(
                text(
                    "SELECT id, circle_id, from_leader_id, successor_id, "
                    "status, expires_at, created_at "
                    "FROM circles.list_own_transfers(:p_actor)"
                ),
                {"p_actor": actor.subject},
            )
        ).all()
    return TransferListResponse(
        items=[
            TransferOfferView(
                id=r.id,
                circle_id=r.circle_id,
                from_leader_id=r.from_leader_id,
                successor_id=r.successor_id,
                status=str(r.status),
                expires_at=r.expires_at,
                created_at=r.created_at,
            )
            for r in rows
        ],
        next_cursor=None,
        server_time=datetime.now(UTC),
    )


async def disband_circle(
    db: Database,
    *,
    actor: Actor,
    circle_id: UUID,
    idempotency_key: UUID,
    idempotency_secret: bytes,
) -> MembershipMutationResponse:
    holder: dict[str, object] = {}

    async def _policy(session: AsyncSession, existing_id: UUID | None) -> bool:
        return True

    async def _effect(session: AsyncSession) -> UUID:
        row = (
            await session.execute(
                text("SELECT outcome, version FROM circles.disband_circle(:p_cid, :p_actor)"),
                {"p_cid": circle_id, "p_actor": actor.subject},
            )
        ).one()
        outcome = str(row.outcome)
        if outcome == "not_found":
            raise HTTPException(404)
        if outcome == "forbidden":
            raise HTTPException(403)
        if outcome == "already_disbanded":
            raise HTTPException(409)
        holder["version"] = int(row.version)
        await enqueue(
            session,
            Event(
                event_id=uuid4(),
                stream=circle_id,
                seq=time.time_ns() // 1000,
                kind="circles.disbanded",
                resource_id=circle_id,
                version=int(row.version),
                occurred_at=datetime.now(UTC),
            ),
            EVENTS["circles.disbanded"],
        )
        return circle_id

    await mutate(
        db,
        actor,
        "circles.disband",
        circle_id,
        idempotency_key,
        MembershipMutationResponse(circle_id=circle_id, status="disbanded", version=1),
        idempotency_secret,
        _policy,
        _effect,
    )
    return MembershipMutationResponse(
        circle_id=circle_id,
        status="disbanded",
        version=int(str(holder.get("version", 1))),
    )
