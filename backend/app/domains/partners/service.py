"""Partner availability, assignment listing, and rotation services."""

from __future__ import annotations

from datetime import date
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import text

from app.core.db.runtime import Database
from app.core.security.context import Actor, scoped
from app.domains.partners.wire import (
    AssignmentListResponse,
    AvailabilityListResponse,
    AvailabilityPutRequest,
    AvailabilityResponse,
    PartnerAssignmentView,
)


async def list_availability(
    db: Database,
    *,
    actor: Actor,
    circle_id: str | None = None,
    local_date: date | None = None,
) -> AvailabilityListResponse:
    parsed_circle: UUID | None = None
    if circle_id is not None:
        try:
            parsed_circle = UUID(circle_id)
        except ValueError:
            raise HTTPException(status_code=422, detail="invalid_circle_id") from None
    async with scoped(db, actor, "partners.availability.read", actor.subject) as session:
        rows = (
            await session.execute(
                text(
                    "SELECT circle_id, local_date, available "
                    "FROM partners.list_my_availability(:p_helper, :p_circle, :p_date)"
                ),
                {"p_helper": actor.subject, "p_circle": parsed_circle, "p_date": local_date},
            )
        ).all()
    return AvailabilityListResponse(
        items=[
            AvailabilityResponse(
                circle_id=r.circle_id,
                local_date=r.local_date,
                available=bool(r.available),
            )
            for r in rows
        ]
    )


async def set_availability(
    db: Database,
    *,
    actor: Actor,
    payload: AvailabilityPutRequest,
) -> AvailabilityResponse:
    async with scoped(db, actor, "partners.availability.write", payload.circle_id) as session:
        ok = (
            await session.execute(
                text("SELECT partners.set_availability(:p_circle, :p_helper, :p_date, :p_avail)"),
                {
                    "p_circle": payload.circle_id,
                    "p_helper": actor.subject,
                    "p_date": payload.date,
                    "p_avail": payload.available,
                },
            )
        ).scalar_one()
        if not bool(ok):
            raise HTTPException(403)
    return AvailabilityResponse(
        circle_id=payload.circle_id,
        local_date=payload.date,
        available=payload.available,
    )


async def list_assignments(db: Database, *, actor: Actor) -> AssignmentListResponse:
    async with scoped(db, actor, "partners.assignments.list", actor.subject) as session:
        rows = (
            await session.execute(
                text(
                    "SELECT id, circle_id, doer_id, helper_id, local_date, "
                    "contract_id, contract_version, state, expires_at "
                    "FROM partners.list_for_actor(:p_actor)"
                ),
                {"p_actor": actor.subject},
            )
        ).all()
    return AssignmentListResponse(
        items=[
            PartnerAssignmentView(
                id=r.id,
                circle_id=r.circle_id,
                doer_id=r.doer_id,
                helper_id=r.helper_id,
                local_date=r.local_date,
                contract_id=r.contract_id,
                contract_version=int(r.contract_version),
                state=str(r.state),
                expires_at=r.expires_at,
            )
            for r in rows
        ]
    )


async def assign_partner_for_doer(
    db: Database,
    *,
    circle_id: UUID,
    doer_id: UUID,
) -> UUID | None:
    async with db.transaction() as session:
        helper_id = (
            await session.execute(
                text("SELECT partners.assign_for_doer(:p_circle, :p_doer)"),
                {"p_circle": circle_id, "p_doer": doer_id},
            )
        ).scalar_one()
    return UUID(str(helper_id)) if helper_id is not None else None
