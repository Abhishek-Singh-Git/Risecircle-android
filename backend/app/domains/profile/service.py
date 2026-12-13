"""Profile civil time, effective-dated timezone scheduling, and boundary materialization."""

from __future__ import annotations

from datetime import timedelta
from uuid import UUID, uuid4

from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db.runtime import Database
from app.core.outbox.events import Event, enqueue
from app.core.security.context import Actor, scoped
from app.core.time.civil import (
    Clock,
    SystemClock,
    competition_week_key,
    current_week_bounds,
    local_date_at,
    local_day_window,
    schedule_zone_change,
    validate_iana_zone,
)
from app.domains.profile.wire import PatchMeRequest, PatchMeResponse, ProfileView

_BOUNDARY_HANDLER = ("boundary.day.process",)


async def materialize_upcoming_boundaries(
    session: AsyncSession,
    principal_id: UUID,
    zone: str,
    now_utc: Clock,
    days_ahead: int = 2,
) -> int:
    """Materialize [start_utc, end_utc) daily boundary rows idempotently."""
    today = local_date_at(now_utc.now(), zone)
    inserted = 0
    for offset in range(days_ahead):
        d = today + timedelta(days=offset)
        start_utc, end_utc = local_day_window(d, zone)
        created = bool(
            await session.scalar(
                text(
                    "SELECT profile.upsert_day_boundary("
                    ":p_id, :p_principal, :p_date, :p_zone, :p_start, :p_end)"
                ),
                {
                    "p_id": uuid4(),
                    "p_principal": principal_id,
                    "p_date": d,
                    "p_zone": zone,
                    "p_start": start_utc,
                    "p_end": end_utc,
                },
            )
        )
        if created:
            inserted += 1
    return inserted


async def get_profile(
    db: Database,
    actor: Actor,
    *,
    clock: Clock | None = None,
) -> ProfileView:
    clk = clock or SystemClock()
    now_utc = clk.now()
    default_week = competition_week_key(now_utc.date())

    async with scoped(db, actor, "profile.read", actor.subject) as session:
        row = (
            await session.execute(
                text(
                    "SELECT current_zone, display_name, version, email, created_at, "
                    "pending_zone, pending_effective_at "
                    "FROM profile.ensure_active_zone_period(:p_principal, :p_period_id, :p_week)"
                ),
                {
                    "p_principal": actor.subject,
                    "p_period_id": uuid4(),
                    "p_week": default_week,
                },
            )
        ).first()
        if row is None:
            raise HTTPException(401)
        await materialize_upcoming_boundaries(session, actor.subject, row.current_zone, clk)

    local_d = local_date_at(now_utc, row.current_zone)
    return ProfileView(
        id=actor.subject,
        email=row.email,
        display_name=row.display_name,
        zone=row.current_zone,
        state="active",
        version=int(row.version),
        created_at=row.created_at or now_utc,
        server_time=now_utc,
        local_date=local_d,
        pending_zone=row.pending_zone,
        pending_effective_at=row.pending_effective_at,
    )


async def patch_profile(
    db: Database,
    actor: Actor,
    payload: PatchMeRequest,
    *,
    clock: Clock | None = None,
) -> PatchMeResponse:
    clk = clock or SystemClock()
    now_utc = clk.now()

    clean_name: str | None = None
    if payload.display_name is not None:
        stripped = payload.display_name.strip()
        if not 1 <= len(stripped) <= 50:
            raise HTTPException(422)
        clean_name = stripped

    if payload.zone is not None:
        validate_iana_zone(payload.zone)

    if clean_name is None and payload.zone is None:
        raise HTTPException(422)

    async with scoped(db, actor, "profile.patch", actor.subject) as session:
        current = (
            await session.execute(
                text(
                    "SELECT current_zone, display_name, version, email, created_at, "
                    "pending_zone, pending_effective_at "
                    "FROM profile.ensure_active_zone_period(:p_principal, :p_period_id, :p_week)"
                ),
                {
                    "p_principal": actor.subject,
                    "p_period_id": uuid4(),
                    "p_week": competition_week_key(now_utc.date()),
                },
            )
        ).first()
        if current is None:
            raise HTTPException(401)

        effective_at = None
        curr_week_key = None
        next_week_key = None
        week_start = None
        week_end = None
        travel_gap = 0
        new_zone = payload.zone

        if new_zone is not None:
            max_credited = await session.scalar(
                text("SELECT profile.max_credited_date(:p_principal)"),
                {"p_principal": actor.subject},
            )
            effective_at, target_date, travel_gap = schedule_zone_change(
                now_utc, current.current_zone, new_zone, max_credited
            )
            curr_week_key, week_start, week_end = current_week_bounds(now_utc, current.current_zone)
            next_week_key = competition_week_key(target_date)

        res = (
            await session.execute(
                text(
                    "SELECT outcome, version, current_zone, display_name, email, "
                    "effective_at, pending_zone, pending_effective_at "
                    "FROM profile.update_profile("
                    ":p_principal, :p_expected_ver, :p_name, :p_new_zone, "
                    ":p_effective_at, :p_curr_wk, :p_next_wk, :p_wk_start, :p_wk_end, "
                    ":p_gap, :p_new_period_id, :p_snap_id)"
                ),
                {
                    "p_principal": actor.subject,
                    "p_expected_ver": payload.version,
                    "p_name": clean_name,
                    "p_new_zone": new_zone,
                    "p_effective_at": effective_at,
                    "p_curr_wk": curr_week_key,
                    "p_next_wk": next_week_key,
                    "p_wk_start": week_start,
                    "p_wk_end": week_end,
                    "p_gap": travel_gap,
                    "p_new_period_id": uuid4(),
                    "p_snap_id": uuid4(),
                },
            )
        ).one()

        if res.outcome == "denied":
            raise HTTPException(401)
        if res.outcome in {"conflict", "pending_exists"}:
            raise HTTPException(409)

        await materialize_upcoming_boundaries(session, actor.subject, res.current_zone, clk)

        if new_zone is not None and effective_at is not None:
            boundary_id = uuid4()
            await enqueue(
                session,
                Event(
                    event_id=uuid4(),
                    stream=actor.subject,
                    seq=int(res.version),
                    kind="profile.boundary.scheduled",
                    resource_id=boundary_id,
                    version=int(res.version),
                    occurred_at=now_utc,
                ),
                _BOUNDARY_HANDLER,
                due=effective_at,
                due_key=boundary_id,
            )

    local_d = local_date_at(now_utc, res.current_zone)
    view = ProfileView(
        id=actor.subject,
        email=res.email,
        display_name=res.display_name,
        zone=res.current_zone,
        state="active",
        version=int(res.version),
        created_at=current.created_at or now_utc,
        server_time=now_utc,
        local_date=local_d,
        pending_zone=res.pending_zone,
        pending_effective_at=res.pending_effective_at,
    )
    return PatchMeResponse(
        profile=view,
        effective_at=res.effective_at,
        server_time=now_utc,
        local_date=local_d,
        travel_gap_days=travel_gap,
    )
