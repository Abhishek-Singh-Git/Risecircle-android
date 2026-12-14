"""S62 shared rituals service: DST-safe UTC expansion, consent, check-ins, cancellation."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db.runtime import Database
from app.core.security.context import Actor, scoped
from app.domains.rituals.wire import (
    CheckinView,
    CreateRitualRequest,
    OccurrenceView,
    RitualDecisionRequest,
    RitualMemberView,
    RitualsListResponse,
    RitualView,
)


def expand_occurrences(
    *,
    starts_at_local: str,
    organizer_zone: str,
    duration_minutes: int,
    recurrence: str,
    occurrence_count: int,
    now: datetime | None = None,
) -> list[tuple[int, datetime, datetime]]:
    """Expand finite recurrence into UTC windows; skip DST gaps, use fold=0 for repeats."""
    try:
        tz = ZoneInfo(organizer_zone)
    except ZoneInfoNotFoundError as exc:
        raise HTTPException(status_code=422, detail="invalid_timezone") from exc

    try:
        parsed = datetime.fromisoformat(starts_at_local)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="invalid_local_datetime") from exc

    naive_base = parsed.replace(tzinfo=None)
    count = 1 if recurrence == "once" else occurrence_count
    ref_now = now or datetime.now(UTC)
    max_start = ref_now + timedelta(days=30)

    windows: list[tuple[int, datetime, datetime]] = []
    seq = 0
    for week_idx in range(count):
        candidate_naive = naive_base + timedelta(weeks=week_idx)
        local_dt = candidate_naive.replace(tzinfo=tz, fold=0)
        utc_start = local_dt.astimezone(UTC)
        roundtrip_naive = utc_start.astimezone(tz).replace(tzinfo=None)
        if roundtrip_naive != candidate_naive:
            # Nonexistent local time during spring-forward DST gap -> skip per D20
            continue
        if week_idx == 0 and (utc_start < ref_now - timedelta(minutes=5) or utc_start > max_start):
            raise HTTPException(status_code=422, detail="start_out_of_window")
        seq += 1
        windows.append((seq, utc_start, utc_start + timedelta(minutes=duration_minutes)))

    if not windows:
        raise HTTPException(status_code=422, detail="no_valid_occurrences")
    return windows


async def _load_ritual_view(
    session: AsyncSession,
    *,
    ritual_id: UUID,
    viewer_id: UUID,
) -> RitualView:
    r = (
        await session.execute(
            text(
                "SELECT id, circle_id, organizer_id, title, preset_kind, organizer_zone, "
                "       duration_minutes, recurrence, status "
                "FROM rituals.rituals WHERE id = :rid"
            ),
            {"rid": ritual_id},
        )
    ).one()
    m_rows = (
        await session.execute(
            text(
                "SELECT principal_id, role, status FROM rituals.ritual_members "
                "WHERE ritual_id = :rid ORDER BY role ASC, principal_id ASC"
            ),
            {"rid": ritual_id},
        )
    ).all()
    o_rows = (
        await session.execute(
            text(
                "SELECT o.id, o.seq, o.starts_at, o.ends_at, o.status, "
                "       (SELECT COUNT(*) FROM rituals.checkins c WHERE c.occurrence_id = o.id) "
                "         AS chk_cnt, "
                "       EXISTS(SELECT 1 FROM rituals.checkins c "
                "              WHERE c.occurrence_id = o.id AND c.principal_id = :vid) "
                "         AS my_chk "
                "FROM rituals.occurrences o "
                "WHERE o.ritual_id = :rid ORDER BY o.seq ASC"
            ),
            {"rid": ritual_id, "vid": viewer_id},
        )
    ).all()
    return RitualView(
        ritual_id=UUID(str(r.id)),
        circle_id=UUID(str(r.circle_id)),
        organizer_id=UUID(str(r.organizer_id)),
        title=str(r.title),
        preset_kind=r.preset_kind,
        organizer_zone=str(r.organizer_zone),
        duration_minutes=int(r.duration_minutes),
        recurrence=str(r.recurrence),
        status=str(r.status),
        members=[
            RitualMemberView(
                principal_id=UUID(str(m.principal_id)),
                role=str(m.role),
                status=str(m.status),
            )
            for m in m_rows
        ],
        occurrences=[
            OccurrenceView(
                occurrence_id=UUID(str(o.id)),
                seq=int(o.seq),
                starts_at=o.starts_at,
                ends_at=o.ends_at,
                status=str(o.status),
                checked_in_count=int(o.chk_cnt),
                my_checked_in=bool(o.my_chk),
            )
            for o in o_rows
        ],
    )


async def create_ritual(
    db: Database,
    *,
    actor: Actor,
    circle_id: UUID,
    body: CreateRitualRequest,
    now: datetime | None = None,
) -> RitualView:
    invitees = list(dict.fromkeys(m for m in body.member_ids if m != actor.subject))
    if not invitees:
        raise HTTPException(status_code=422, detail="ritual_requires_two_members")

    windows = expand_occurrences(
        starts_at_local=body.starts_at_local,
        organizer_zone=body.organizer_zone,
        duration_minutes=body.duration_minutes,
        recurrence=body.recurrence,
        occurrence_count=body.occurrence_count,
        now=now,
    )
    ts = now or datetime.now(UTC)

    async with scoped(db, actor, "rituals.create", circle_id) as session:
        is_mem = (
            await session.execute(
                text("SELECT challenges.is_circle_member(:cid, :pid)"),
                {"cid": circle_id, "pid": actor.subject},
            )
        ).scalar_one()
        if not is_mem:
            raise HTTPException(status_code=403, detail="not_circle_member")

        for m in invitees:
            m_ok = (
                await session.execute(
                    text("SELECT challenges.is_circle_member(:cid, :pid)"),
                    {"cid": circle_id, "pid": m},
                )
            ).scalar_one()
            if not m_ok:
                raise HTTPException(status_code=403, detail="cross_circle_invite_forbidden")
            blocked = (
                await session.execute(
                    text("SELECT challenges.is_blocked_pair(:a, :b)"),
                    {"a": actor.subject, "b": m},
                )
            ).scalar_one()
            if blocked:
                raise HTTPException(status_code=403, detail="blocked_pair_forbidden")

        ritual_id = uuid4()
        await session.execute(
            text(
                "INSERT INTO rituals.rituals "
                "(id, circle_id, organizer_id, title, preset_kind, organizer_zone, "
                " duration_minutes, recurrence, occurrence_count, status, created_at) "
                "VALUES (:id, :cid, :org, :title, :pk, :oz, :dur, :rec, :oc, 'active', :ts)"
            ),
            {
                "id": ritual_id,
                "cid": circle_id,
                "org": actor.subject,
                "title": body.title.strip(),
                "pk": body.preset_kind,
                "oz": body.organizer_zone,
                "dur": body.duration_minutes,
                "rec": body.recurrence,
                "oc": 1 if body.recurrence == "once" else body.occurrence_count,
                "ts": ts,
            },
        )
        await session.execute(
            text(
                "INSERT INTO rituals.ritual_members "
                "(id, ritual_id, circle_id, principal_id, role, status, decided_at) "
                "VALUES (:id, :rid, :cid, :pid, 'organizer', 'accepted', :ts)"
            ),
            {"id": uuid4(), "rid": ritual_id, "cid": circle_id, "pid": actor.subject, "ts": ts},
        )
        for m in invitees:
            await session.execute(
                text(
                    "INSERT INTO rituals.ritual_members "
                    "(id, ritual_id, circle_id, principal_id, role, status) "
                    "VALUES (:id, :rid, :cid, :pid, 'participant', 'invited')"
                ),
                {"id": uuid4(), "rid": ritual_id, "cid": circle_id, "pid": m},
            )
        for seq, start_utc, end_utc in windows:
            await session.execute(
                text(
                    "INSERT INTO rituals.occurrences "
                    "(id, ritual_id, circle_id, seq, starts_at, ends_at, status) "
                    "VALUES (:id, :rid, :cid, :seq, :sa, :ea, 'scheduled')"
                ),
                {
                    "id": uuid4(),
                    "rid": ritual_id,
                    "cid": circle_id,
                    "seq": seq,
                    "sa": start_utc,
                    "ea": end_utc,
                },
            )
        return await _load_ritual_view(session, ritual_id=ritual_id, viewer_id=actor.subject)


async def list_my_rituals(
    db: Database,
    *,
    actor: Actor,
) -> RitualsListResponse:
    async with scoped(db, actor, "rituals.list", actor.subject) as session:
        r_ids = (
            await session.execute(
                text(
                    "SELECT r.id FROM rituals.rituals r "
                    "JOIN rituals.ritual_members rm ON rm.ritual_id = r.id "
                    "WHERE rm.principal_id = :pid "
                    "ORDER BY r.created_at DESC, r.id ASC"
                ),
                {"pid": actor.subject},
            )
        ).all()
        views = [
            await _load_ritual_view(session, ritual_id=UUID(str(row.id)), viewer_id=actor.subject)
            for row in r_ids
        ]
        return RitualsListResponse(rituals=views)


async def decide_ritual(
    db: Database,
    *,
    actor: Actor,
    ritual_id: UUID,
    body: RitualDecisionRequest,
    now: datetime | None = None,
) -> RitualView:
    ts = now or datetime.now(UTC)
    async with scoped(db, actor, "rituals.decide", ritual_id) as session:
        r = (
            await session.execute(
                text("SELECT id, status FROM rituals.rituals WHERE id = :rid"),
                {"rid": ritual_id},
            )
        ).first()
        if r is None:
            raise HTTPException(status_code=404, detail="ritual_not_found")
        if r.status != "active":
            raise HTTPException(status_code=409, detail="ritual_not_active")

        mem = (
            await session.execute(
                text(
                    "SELECT id, role, status FROM rituals.ritual_members "
                    "WHERE ritual_id = :rid AND principal_id = :pid FOR UPDATE"
                ),
                {"rid": ritual_id, "pid": actor.subject},
            )
        ).first()
        if mem is None:
            raise HTTPException(status_code=403, detail="not_ritual_member")

        new_status = {
            "accept": "accepted",
            "decline": "declined",
            "withdraw": "withdrawn",
        }[body.decision]
        await session.execute(
            text(
                "UPDATE rituals.ritual_members SET status = :st, decided_at = :ts WHERE id = :mid"
            ),
            {"st": new_status, "ts": ts, "mid": UUID(str(mem.id))},
        )

        # If organizer withdraws or fewer than 2 members remain eligible (accepted/invited),
        # cancel future occurrences per D20.
        if mem.role == "organizer" and body.decision in ("decline", "withdraw"):
            await _cancel_future(session, ritual_id=ritual_id, ts=ts)
        else:
            viable = int(
                (
                    await session.execute(
                        text(
                            "SELECT COUNT(*) FROM rituals.ritual_members "
                            "WHERE ritual_id = :rid AND status IN ('accepted', 'invited')"
                        ),
                        {"rid": ritual_id},
                    )
                ).scalar_one()
            )
            if viable < 2:
                await _cancel_future(session, ritual_id=ritual_id, ts=ts)

        return await _load_ritual_view(session, ritual_id=ritual_id, viewer_id=actor.subject)


async def _cancel_future(session: AsyncSession, *, ritual_id: UUID, ts: datetime) -> None:
    await session.execute(
        text("SELECT rituals.cancel_future(:rid, :ts)"),
        {"rid": ritual_id, "ts": ts},
    )


async def cancel_ritual(
    db: Database,
    *,
    actor: Actor,
    ritual_id: UUID,
    now: datetime | None = None,
) -> RitualView:
    ts = now or datetime.now(UTC)
    async with scoped(db, actor, "rituals.cancel", ritual_id) as session:
        r = (
            await session.execute(
                text(
                    "SELECT id, organizer_id, status FROM rituals.rituals "
                    "WHERE id = :rid FOR UPDATE"
                ),
                {"rid": ritual_id},
            )
        ).first()
        if r is None:
            raise HTTPException(status_code=404, detail="ritual_not_found")
        if UUID(str(r.organizer_id)) != actor.subject:
            raise HTTPException(status_code=403, detail="organizer_only")
        await _cancel_future(session, ritual_id=ritual_id, ts=ts)
        return await _load_ritual_view(session, ritual_id=ritual_id, viewer_id=actor.subject)


async def check_in_occurrence(
    db: Database,
    *,
    actor: Actor,
    occurrence_id: UUID,
    now: datetime | None = None,
) -> CheckinView:
    ts = now or datetime.now(UTC)
    async with scoped(db, actor, "rituals.checkin", occurrence_id) as session:
        occ = (
            await session.execute(
                text(
                    "SELECT o.id, o.ritual_id, o.circle_id, o.starts_at, o.ends_at, o.status, "
                    "       r.status AS ritual_status "
                    "FROM rituals.occurrences o "
                    "JOIN rituals.rituals r ON r.id = o.ritual_id "
                    "WHERE o.id = :oid"
                ),
                {"oid": occurrence_id},
            )
        ).first()
        if occ is None:
            raise HTTPException(status_code=404, detail="occurrence_not_found")

        ritual_id = UUID(str(occ.ritual_id))
        circle_id = UUID(str(occ.circle_id))

        is_mem = (
            await session.execute(
                text("SELECT challenges.is_circle_member(:cid, :pid)"),
                {"cid": circle_id, "pid": actor.subject},
            )
        ).scalar_one()
        if not is_mem:
            raise HTTPException(status_code=403, detail="not_circle_member")

        mem = (
            await session.execute(
                text(
                    "SELECT status FROM rituals.ritual_members "
                    "WHERE ritual_id = :rid AND principal_id = :pid"
                ),
                {"rid": ritual_id, "pid": actor.subject},
            )
        ).first()
        if mem is None or mem.status != "accepted":
            raise HTTPException(status_code=403, detail="not_accepted_participant")

        if occ.ritual_status != "active" or occ.status != "scheduled":
            raise HTTPException(status_code=409, detail="occurrence_canceled")

        accepted_cnt = int(
            (
                await session.execute(
                    text(
                        "SELECT COUNT(*) FROM rituals.ritual_members "
                        "WHERE ritual_id = :rid AND status = 'accepted'"
                    ),
                    {"rid": ritual_id},
                )
            ).scalar_one()
        )
        if accepted_cnt < 2:
            raise HTTPException(status_code=409, detail="insufficient_consent")

        if not (occ.starts_at <= ts <= occ.ends_at):
            raise HTTPException(status_code=409, detail="outside_active_window")

        await session.execute(
            text(
                "INSERT INTO rituals.checkins "
                "(id, occurrence_id, ritual_id, circle_id, principal_id, checked_in_at) "
                "VALUES (:id, :oid, :rid, :cid, :pid, :ts) "
                "ON CONFLICT (occurrence_id, principal_id) DO NOTHING"
            ),
            {
                "id": uuid4(),
                "oid": occurrence_id,
                "rid": ritual_id,
                "cid": circle_id,
                "pid": actor.subject,
                "ts": ts,
            },
        )
        chk = (
            await session.execute(
                text(
                    "SELECT checked_in_at FROM rituals.checkins "
                    "WHERE occurrence_id = :oid AND principal_id = :pid"
                ),
                {"oid": occurrence_id, "pid": actor.subject},
            )
        ).one()
        return CheckinView(
            occurrence_id=occurrence_id,
            ritual_id=ritual_id,
            principal_id=actor.subject,
            checked_in_at=chk.checked_in_at,
        )


async def cancel_rituals_on_member_exit(
    session: AsyncSession,
    *,
    circle_id: UUID,
    principal_id: UUID,
    now: datetime | None = None,
) -> int:
    """Cancel organizer rituals on exit and withdraw participant from future occurrences."""
    ts = now or datetime.now(UTC)
    await session.execute(text("SELECT set_config('rise.scope', 'worker:rituals', true)"))
    org_rituals = (
        await session.execute(
            text(
                "SELECT id FROM rituals.rituals "
                "WHERE circle_id = :cid AND organizer_id = :pid AND status = 'active'"
            ),
            {"cid": circle_id, "pid": principal_id},
        )
    ).all()
    for row in org_rituals:
        await _cancel_future(session, ritual_id=UUID(str(row.id)), ts=ts)
    await session.execute(
        text(
            "UPDATE rituals.ritual_members SET status = 'withdrawn', decided_at = :ts "
            "WHERE circle_id = :cid AND principal_id = :pid AND status IN ('invited', 'accepted')"
        ),
        {"cid": circle_id, "pid": principal_id, "ts": ts},
    )
    return len(org_rituals)
