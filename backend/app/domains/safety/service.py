"""Safety domain services: reporting, bidirectional blocking, and atomic revocation."""

from __future__ import annotations

import time
from datetime import UTC, datetime
from uuid import UUID, uuid4

from fastapi import HTTPException
from sqlalchemy import text

from app.core.db.runtime import Database
from app.core.idempotency.guard import mutate
from app.core.outbox.events import Event, enqueue
from app.core.security.context import Actor, scoped
from app.domains.safety.registry import (
    TargetNotVisibleError,
    UnregisteredPolicyError,
    resolve_report_target,
    run_block_cleanup_hooks,
)
from app.domains.safety.wire import (
    BlockedListResponse,
    BlockedPrincipalItem,
    BlockStateResponse,
    ReportAcceptedResponse,
    ReportCreateRequest,
)
from app.jobs.registry import EVENTS


async def create_report(
    db: Database,
    *,
    actor: Actor,
    idempotency_key: UUID,
    idempotency_secret: bytes,
    payload: ReportCreateRequest,
) -> ReportAcceptedResponse:
    report_id = uuid4()
    holder: dict[str, object] = {}

    target_uuid = UUID(payload.target_id)

    async def _policy(session: object, existing_id: UUID | None) -> bool:
        return True

    async def _effect(session) -> UUID:  # type: ignore[no-untyped-def]
        try:
            await resolve_report_target(session, actor.subject, payload.kind, target_uuid)
        except (UnregisteredPolicyError, TargetNotVisibleError) as exc:
            raise HTTPException(404) from exc

        row = (
            await session.execute(
                text(
                    "SELECT report_id, status, escalation_due_at "
                    "FROM safety.create_report("
                    ":p_id, :p_reporter, :p_kind, :p_target, :p_reason)"
                ),
                {
                    "p_id": report_id,
                    "p_reporter": actor.subject,
                    "p_kind": payload.kind,
                    "p_target": target_uuid,
                    "p_reason": payload.reason,
                },
            )
        ).one()
        holder["report_id"] = row.report_id
        holder["status"] = str(row.status)
        holder["escalation_due_at"] = row.escalation_due_at
        await enqueue(
            session,
            Event(
                event_id=uuid4(),
                stream=actor.subject,
                seq=time.time_ns() // 1000,
                kind="safety.report.created",
                resource_id=row.report_id,
                version=1,
                occurred_at=datetime.now(UTC),
            ),
            EVENTS["safety.report.created"],
        )
        return UUID(str(row.report_id))

    resolved_id = await mutate(
        db,
        actor,
        "safety.report.create",
        actor.subject,
        idempotency_key,
        payload,
        idempotency_secret,
        _policy,
        _effect,
    )
    if "report_id" in holder:
        return ReportAcceptedResponse(
            report_id=UUID(str(holder["report_id"])),
            status=str(holder["status"]),
            escalation_due_at=holder["escalation_due_at"],  # type: ignore[arg-type]
        )

    # Idempotent replay: fetch existing report status without leaking reporter elsewhere.
    async with scoped(db, actor, "safety.report.read", actor.subject) as session:
        row = (
            await session.execute(
                text(
                    "SELECT report_id, status, escalation_due_at "
                    "FROM safety.get_own_report(:p_id, :p_reporter)"
                ),
                {"p_id": resolved_id, "p_reporter": actor.subject},
            )
        ).one()
    return ReportAcceptedResponse(
        report_id=row.report_id,
        status=str(row.status),
        escalation_due_at=row.escalation_due_at,
    )


async def put_block(
    db: Database,
    *,
    actor: Actor,
    blocked_principal: UUID,
) -> BlockStateResponse:
    if blocked_principal == actor.subject:
        raise HTTPException(422)
    async with scoped(db, actor, "safety.block.put", actor.subject) as session:
        row = (
            await session.execute(
                text(
                    "SELECT id, newly_blocked, updated_at FROM safety.put_block(:p_a, :p_b, :p_id)"
                ),
                {"p_a": actor.subject, "p_b": blocked_principal, "p_id": uuid4()},
            )
        ).one()
        if bool(row.newly_blocked):
            await run_block_cleanup_hooks(session, actor.subject, blocked_principal)
            await enqueue(
                session,
                Event(
                    event_id=uuid4(),
                    stream=actor.subject,
                    seq=time.time_ns() // 1000,
                    kind="safety.relationship.blocked",
                    resource_id=row.id,
                    version=1,
                    occurred_at=datetime.now(UTC),
                ),
                EVENTS["safety.relationship.blocked"],
            )
    return BlockStateResponse(
        blocked_principal_id=blocked_principal,
        active=True,
        updated_at=row.updated_at,
    )


async def delete_block(
    db: Database,
    *,
    actor: Actor,
    blocked_principal: UUID,
) -> None:
    if blocked_principal == actor.subject:
        raise HTTPException(422)
    async with scoped(db, actor, "safety.block.delete", actor.subject) as session:
        await session.execute(
            text("SELECT safety.delete_block(:p_a, :p_b)"),
            {"p_a": actor.subject, "p_b": blocked_principal},
        )


async def list_blocks(
    db: Database,
    *,
    actor: Actor,
    limit: int = 20,
) -> BlockedListResponse:
    bounded = max(1, min(limit, 50))
    async with scoped(db, actor, "safety.block.list", actor.subject) as session:
        rows = (
            await session.execute(
                text("SELECT blocked_id, updated_at FROM safety.list_blocks(:p_a, :p_limit)"),
                {"p_a": actor.subject, "p_limit": bounded},
            )
        ).all()
    return BlockedListResponse(
        items=[
            BlockedPrincipalItem(
                blocked_principal_id=row.blocked_id,
                updated_at=row.updated_at,
            )
            for row in rows
        ],
        next_cursor=None,
        server_time=datetime.now(UTC),
    )
