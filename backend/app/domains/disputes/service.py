"""S53 service: open appeal, record written statements, view case (no media retention)."""

from __future__ import annotations

import html
from datetime import datetime, timedelta
from typing import Literal, cast
from uuid import UUID, uuid4

from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from app.core.db.runtime import Database
from app.core.outbox.events import Event, enqueue
from app.core.security.context import Actor, scoped
from app.domains.disputes.wire import (
    DisputeStatementView,
    DisputeStatus,
    DisputeView,
)

APPEAL_WINDOW = timedelta(hours=48)
STATEMENT_WINDOW = timedelta(hours=24)
REVIEW_TARGET_WINDOW = timedelta(hours=72)


def _clean_plain_text(raw: str) -> str:
    cleaned = html.escape(raw.strip(), quote=True)
    if not cleaned or len(cleaned) > 1000:
        raise HTTPException(status_code=422, detail="invalid_statement_length")
    return cleaned


async def open_dispute(
    db: Database,
    *,
    actor: Actor,
    attempt_id: UUID,
    statement: str,
) -> DisputeView:
    body = _clean_plain_text(statement)
    async with scoped(db, actor, "disputes.open", attempt_id) as session:
        db_now: datetime = (await session.execute(text("SELECT clock_timestamp()"))).scalar_one()

        att = (
            await session.execute(
                text("SELECT * FROM disputes.get_attempt_for_dispute(:aid, :actor)"),
                {"aid": attempt_id, "actor": actor.subject},
            )
        ).first()
        if att is None:
            raise HTTPException(status_code=403, detail="attempt_not_disputable")
        if db_now > att.resolved_at + APPEAL_WINDOW:
            raise HTTPException(status_code=409, detail="appeal_window_closed")

        case_id = uuid4()
        statement_due = db_now + STATEMENT_WINDOW
        review_target = db_now + REVIEW_TARGET_WINDOW

        try:
            await session.execute(
                text(
                    "INSERT INTO disputes.disputes "
                    "(id, attempt_id, opened_by, participant_id, reviewer_id, "
                    "initial_outcome, status, version, statement_due_at, "
                    "review_target_at, opened_at) "
                    "VALUES (:id, :aid, :opener, :part, :rev, :out, 'open', 1, "
                    ":sdue, :rtarget, :now)"
                ),
                {
                    "id": case_id,
                    "aid": attempt_id,
                    "opener": actor.subject,
                    "part": UUID(str(att.participant_id)),
                    "rev": UUID(str(att.reviewer_id)),
                    "out": str(att.outcome),
                    "sdue": statement_due,
                    "rtarget": review_target,
                    "now": db_now,
                },
            )
        except IntegrityError as exc:
            raise HTTPException(status_code=409, detail="dispute_already_exists") from exc

        await session.execute(
            text(
                "INSERT INTO disputes.statements "
                "(id, case_id, party_id, role, body, created_at, updated_at) "
                "VALUES (:id, :cid, :party, 'appellant', :body, :now, :now)"
            ),
            {"id": uuid4(), "cid": case_id, "party": actor.subject, "body": body, "now": db_now},
        )
        await session.execute(
            text("SELECT set_config('rise.scope', :scope, true)"),
            {"scope": str(case_id)},
        )
        await enqueue(
            session,
            Event(
                event_id=uuid4(),
                stream=case_id,
                seq=1,
                version=1,
                kind="disputes.case.opened",
                resource_id=case_id,
                occurred_at=db_now,
            ),
            ("disputes.case.escalate",),
        )
    return await get_dispute(db, actor=actor, case_id=case_id)


async def get_attempt_dispute(db: Database, *, actor: Actor, attempt_id: UUID) -> DisputeView:
    async with scoped(db, actor, "disputes.read", attempt_id) as session:
        case_id = await session.scalar(
            text(
                "SELECT id FROM disputes.disputes WHERE attempt_id = :aid "
                "AND (participant_id = :actor OR reviewer_id = :actor)"
            ),
            {"aid": attempt_id, "actor": actor.subject},
        )
    if case_id is None:
        raise HTTPException(status_code=404, detail="dispute_not_found")
    return await get_dispute(db, actor=actor, case_id=case_id)


async def get_dispute(
    db: Database,
    *,
    actor: Actor,
    case_id: UUID,
) -> DisputeView:
    async with scoped(db, actor, "disputes.read", case_id) as session:
        row = (
            await session.execute(
                text(
                    "SELECT id, attempt_id, initial_outcome, status, version, "
                    "statement_due_at, review_target_at, opened_at, closed_at "
                    "FROM disputes.disputes WHERE id = :cid"
                ),
                {"cid": case_id},
            )
        ).first()
        if row is None:
            raise HTTPException(status_code=404, detail="dispute_not_found")

        stmt_rows = (
            await session.execute(
                text(
                    "SELECT party_id, role, body, updated_at "
                    "FROM disputes.statements WHERE case_id = :cid ORDER BY created_at ASC"
                ),
                {"cid": case_id},
            )
        ).all()
        dec = (
            await session.execute(
                text(
                    "SELECT resulting_outcome, rationale "
                    "FROM disputes.case_decisions WHERE case_id = :cid"
                ),
                {"cid": case_id},
            )
        ).first()

        status_str = str(row.status)
        return DisputeView(
            case_id=UUID(str(row.id)),
            attempt_id=UUID(str(row.attempt_id)),
            initial_outcome=cast(
                Literal["passed", "unreviewed_pass", "failed"], str(row.initial_outcome)
            ),
            status=cast(DisputeStatus, status_str),
            provisional=status_str in {"open", "assigned"},
            version=int(row.version),
            statement_due_at=row.statement_due_at,
            review_target_at=row.review_target_at,
            opened_at=row.opened_at,
            closed_at=row.closed_at,
            resulting_outcome=str(dec.resulting_outcome) if dec is not None else None,
            decision_rationale=str(dec.rationale) if dec is not None else None,
            statements=[
                DisputeStatementView(
                    party_id=UUID(str(s.party_id)),
                    role=cast(Literal["appellant", "respondent"], str(s.role)),
                    body=str(s.body),
                    updated_at=s.updated_at,
                )
                for s in stmt_rows
            ],
        )


async def put_statement(
    db: Database,
    *,
    actor: Actor,
    case_id: UUID,
    statement: str,
) -> DisputeView:
    body = _clean_plain_text(statement)
    async with scoped(db, actor, "disputes.statement", case_id) as session:
        db_now: datetime = (await session.execute(text("SELECT clock_timestamp()"))).scalar_one()
        row = (
            await session.execute(
                text(
                    "SELECT id, opened_by, status, statement_due_at "
                    "FROM disputes.disputes WHERE id = :cid FOR UPDATE"
                ),
                {"cid": case_id},
            )
        ).first()
        if row is None:
            raise HTTPException(status_code=404, detail="dispute_not_found")
        if str(row.status) not in {"open", "assigned"}:
            raise HTTPException(status_code=409, detail="dispute_closed")
        if db_now > row.statement_due_at:
            raise HTTPException(status_code=409, detail="statement_window_closed")

        role = "appellant" if UUID(str(row.opened_by)) == actor.subject else "respondent"
        await session.execute(
            text(
                "INSERT INTO disputes.statements "
                "(id, case_id, party_id, role, body, created_at, updated_at) "
                "VALUES (:id, :cid, :party, :role, :body, :now, :now) "
                "ON CONFLICT (case_id, party_id) DO UPDATE "
                "SET body = EXCLUDED.body, updated_at = EXCLUDED.updated_at"
            ),
            {
                "id": uuid4(),
                "cid": case_id,
                "party": actor.subject,
                "role": role,
                "body": body,
                "now": db_now,
            },
        )
    return await get_dispute(db, actor=actor, case_id=case_id)
