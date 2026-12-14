"""Workforce admin dispute resolution (S53, no evidence retention)."""

from __future__ import annotations

import html
from datetime import datetime
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import text

from app.admin.config import load_admin_settings
from app.admin.router import _require_admin
from app.core.db.runtime import Database
from app.domains.challenges.resolution.wire import ResultOutcome

admin_disputes_router = APIRouter(prefix="/admin/cases/disputes", tags=["admin-disputes"])


class AdminDisputeDecideRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    outcome: Literal["upheld", "reversed", "insufficient"]
    reason: str = Field(min_length=1, max_length=1000)
    version: int = Field(ge=1)


class AdminDisputeDecisionView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    case_id: UUID
    decision: Literal["upheld", "reversed", "insufficient"]
    resulting_outcome: ResultOutcome
    decided_at: datetime


async def decide_dispute_case(
    db: Database,
    *,
    admin_id: UUID,
    case_id: UUID,
    decision: Literal["upheld", "reversed", "insufficient"],
    reason: str,
    expected_version: int,
) -> AdminDisputeDecisionView:
    rationale = html.escape(reason.strip(), quote=True)
    if not rationale or len(rationale) > 1000:
        raise HTTPException(422, detail="invalid_rationale")

    async with db.transaction() as session:
        db_now: datetime = (await session.execute(text("SELECT clock_timestamp()"))).scalar_one()

        case = (
            await session.execute(
                text(
                    "SELECT d.id, d.attempt_id, d.initial_outcome, d.status, d.version, "
                    "ca.admin_id "
                    "FROM disputes.disputes d "
                    "LEFT JOIN disputes.case_assignments ca ON ca.case_id = d.id "
                    "WHERE d.id = :cid FOR UPDATE OF d"
                ),
                {"cid": case_id},
            )
        ).first()
        if case is None:
            raise HTTPException(404, detail="dispute_not_found")
        if case.admin_id is None or UUID(str(case.admin_id)) != admin_id:
            raise HTTPException(403, detail="unassigned_admin")
        if str(case.status) not in {"open", "assigned"}:
            raise HTTPException(409, detail="dispute_already_decided")
        if int(case.version) != expected_version:
            raise HTTPException(409, detail="version_conflict")

        initial = str(case.initial_outcome)
        if decision in {"upheld", "insufficient"}:
            resulting: ResultOutcome = (
                "passed"
                if initial == "passed"
                else ("unreviewed_pass" if initial == "unreviewed_pass" else "failed")
            )
        else:
            # Reversing a fail without independent verification earns unreviewed_pass per D17
            resulting = "unreviewed_pass" if initial == "failed" else "failed"

        await session.execute(
            text(
                "INSERT INTO disputes.case_decisions "
                "(case_id, admin_id, decision, rationale, resulting_outcome, decided_at) "
                "VALUES (:cid, :aid, :dec, :rat, :res, :ts)"
            ),
            {
                "cid": case_id,
                "aid": admin_id,
                "dec": decision,
                "rat": rationale,
                "res": resulting,
                "ts": db_now,
            },
        )
        await session.execute(
            text(
                "UPDATE disputes.disputes "
                "SET status = :st, version = version + 1, closed_at = :ts "
                "WHERE id = :cid"
            ),
            {"cid": case_id, "st": decision, "ts": db_now},
        )

        if decision == "reversed":
            await session.execute(
                text("SELECT disputes.apply_appeal_reversal(:aid, :out, :adm, :ts)"),
                {
                    "aid": UUID(str(case.attempt_id)),
                    "out": resulting,
                    "adm": admin_id,
                    "ts": db_now,
                },
            )

    return AdminDisputeDecisionView(
        case_id=case_id,
        decision=decision,
        resulting_outcome=resulting,
        decided_at=db_now,
    )


@admin_disputes_router.post("/{case_id}/decide", response_model=AdminDisputeDecisionView)
async def post_admin_decide_dispute(
    request: Request,
    case_id: UUID,
    payload: AdminDisputeDecideRequest,
) -> AdminDisputeDecisionView:
    settings = load_admin_settings()
    admin = await _require_admin(request, settings)
    db: Database = request.app.state.database
    return await decide_dispute_case(
        db,
        admin_id=admin.admin_principal_id,
        case_id=case_id,
        decision=payload.outcome,
        reason=payload.reason,
        expected_version=payload.version,
    )
