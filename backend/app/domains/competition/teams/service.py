"""S59 consenting pairs and teams service, rational ranking, and roster locking."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from fractions import Fraction
from uuid import UUID, uuid4

from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db.runtime import Database
from app.core.security.context import Actor, scoped
from app.domains.competition.teams.wire import (
    CreateTeamRequest,
    TeamInviteDecisionRequest,
    TeamInvitesResponse,
    TeamInviteView,
    TeamRosterView,
)


def monday_for(d: date) -> date:
    return d - timedelta(days=d.weekday())


async def create_team_roster(
    db: Database,
    *,
    actor: Actor,
    circle_id: UUID,
    body: CreateTeamRequest,
) -> TeamRosterView:
    week_start = monday_for(body.week)
    others = list(dict.fromkeys(m for m in body.member_ids if m != actor.subject))
    target_size = 1 + len(others)
    if body.format == "pair" and target_size != 2:
        raise HTTPException(status_code=422, detail="pair_requires_two_members")
    if body.format == "team" and not (3 <= target_size <= 10):
        raise HTTPException(status_code=422, detail="team_requires_three_to_ten_members")

    all_members = [actor.subject, *others]

    async with scoped(db, actor, "competition.teams.create", circle_id) as session:
        is_mem = (
            await session.execute(
                text("SELECT challenges.is_circle_member(:cid, :pid)"),
                {"cid": circle_id, "pid": actor.subject},
            )
        ).scalar_one()
        if not is_mem:
            raise HTTPException(status_code=403, detail="not_circle_member")

        for m in others:
            m_ok = (
                await session.execute(
                    text("SELECT challenges.is_circle_member(:cid, :pid)"),
                    {"cid": circle_id, "pid": m},
                )
            ).scalar_one()
            if not m_ok:
                raise HTTPException(status_code=403, detail="cross_circle_invite_forbidden")

        for i in range(len(all_members)):
            for j in range(i + 1, len(all_members)):
                blocked = (
                    await session.execute(
                        text("SELECT challenges.is_blocked_pair(:a, :b)"),
                        {"a": all_members[i], "b": all_members[j]},
                    )
                ).scalar_one()
                if blocked:
                    raise HTTPException(status_code=403, detail="blocked_pair_forbidden")

        team_id = uuid4()
        roster_id = uuid4()
        now = datetime.now(UTC)

        await session.execute(
            text(
                "INSERT INTO competition.teams "
                "(id, circle_id, format, name, created_by, created_at) "
                "VALUES (:id, :cid, :fmt, :name, :cb, :ts)"
            ),
            {
                "id": team_id,
                "cid": circle_id,
                "fmt": body.format,
                "name": body.name,
                "cb": actor.subject,
                "ts": now,
            },
        )
        await session.execute(
            text(
                "INSERT INTO competition.week_rosters "
                "(id, team_id, circle_id, week_start, format, target_size, status, created_at) "
                "VALUES (:id, :tid, :cid, :ws, :fmt, :tsize, 'forming', :ts)"
            ),
            {
                "id": roster_id,
                "tid": team_id,
                "cid": circle_id,
                "ws": week_start,
                "fmt": body.format,
                "tsize": target_size,
                "ts": now,
            },
        )
        try:
            await session.execute(
                text(
                    "INSERT INTO competition.roster_members "
                    "(id, roster_id, circle_id, week_start, principal_id, state, joined_at) "
                    "VALUES (:id, :rid, :cid, :ws, :pid, 'active', :ts)"
                ),
                {
                    "id": uuid4(),
                    "rid": roster_id,
                    "cid": circle_id,
                    "ws": week_start,
                    "pid": actor.subject,
                    "ts": now,
                },
            )
        except IntegrityError as exc:
            raise HTTPException(status_code=409, detail="already_enrolled_for_week") from exc

        for m in others:
            await session.execute(
                text(
                    "INSERT INTO competition.team_invites "
                    "(id, roster_id, circle_id, week_start, inviter_id, invitee_id, "
                    " status, created_at) "
                    "VALUES (:id, :rid, :cid, :ws, :inviter, :invitee, 'pending', :ts)"
                ),
                {
                    "id": uuid4(),
                    "rid": roster_id,
                    "cid": circle_id,
                    "ws": week_start,
                    "inviter": actor.subject,
                    "invitee": m,
                    "ts": now,
                },
            )

        return TeamRosterView(
            team_id=team_id,
            roster_id=roster_id,
            circle_id=circle_id,
            week_start=week_start,
            format=body.format,
            name=body.name,
            target_size=target_size,
            locked_denominator=None,
            status="forming",
            active_member_count=1,
            pending_invite_count=len(others),
        )


async def list_my_team_invites(
    db: Database,
    *,
    actor: Actor,
) -> TeamInvitesResponse:
    async with scoped(db, actor, "competition.team_invites.list", actor.subject) as session:
        rows = (
            await session.execute(
                text(
                    "SELECT ti.id, ti.roster_id, wr.team_id, ti.circle_id, ti.week_start, "
                    "       wr.format, t.name AS team_name, ti.inviter_id, ti.status, "
                    "       ti.created_at, ti.decided_at "
                    "FROM competition.team_invites ti "
                    "JOIN competition.week_rosters wr ON wr.id = ti.roster_id "
                    "JOIN competition.teams t ON t.id = wr.team_id "
                    "WHERE ti.invitee_id = :pid "
                    "ORDER BY ti.created_at DESC, ti.id ASC"
                ),
                {"pid": actor.subject},
            )
        ).all()
        return TeamInvitesResponse(
            invites=[
                TeamInviteView(
                    invite_id=UUID(str(r.id)),
                    roster_id=UUID(str(r.roster_id)),
                    team_id=UUID(str(r.team_id)),
                    circle_id=UUID(str(r.circle_id)),
                    week_start=r.week_start,
                    format=r.format,
                    team_name=r.team_name,
                    inviter_id=UUID(str(r.inviter_id)),
                    status=str(r.status),
                    created_at=r.created_at,
                    decided_at=r.decided_at,
                )
                for r in rows
            ]
        )


async def decide_team_invite(
    db: Database,
    *,
    actor: Actor,
    invite_id: UUID,
    body: TeamInviteDecisionRequest,
) -> TeamInviteView:
    async with scoped(db, actor, "competition.team_invites.decide", invite_id) as session:
        inv = (
            await session.execute(
                text(
                    "SELECT id, roster_id, circle_id, week_start, inviter_id, invitee_id, "
                    "       status, created_at, decided_at "
                    "FROM competition.team_invites "
                    "WHERE id = :iid FOR UPDATE"
                ),
                {"iid": invite_id},
            )
        ).first()
        if inv is None:
            raise HTTPException(status_code=404, detail="invite_not_found")
        if UUID(str(inv.invitee_id)) != actor.subject:
            raise HTTPException(status_code=403, detail="not_invitee")

        roster = (
            await session.execute(
                text(
                    "SELECT id, team_id, circle_id, week_start, format, target_size, status "
                    "FROM competition.week_rosters WHERE id = :rid FOR UPDATE"
                ),
                {"rid": UUID(str(inv.roster_id))},
            )
        ).one()
        team = (
            await session.execute(
                text("SELECT name FROM competition.teams WHERE id = :tid"),
                {"tid": UUID(str(roster.team_id))},
            )
        ).one()

        if inv.status != "pending":
            raise HTTPException(status_code=409, detail="invite_already_decided")
        if roster.status in ("locked", "ineligible"):
            raise HTTPException(status_code=409, detail="roster_closed")

        now = datetime.now(UTC)
        new_status = "accepted" if body.decision == "accept" else "declined"

        if body.decision == "accept":
            is_mem = (
                await session.execute(
                    text("SELECT challenges.is_circle_member(:cid, :pid)"),
                    {"cid": UUID(str(roster.circle_id)), "pid": actor.subject},
                )
            ).scalar_one()
            if not is_mem:
                raise HTTPException(status_code=403, detail="not_circle_member")

            existing_members = (
                await session.execute(
                    text(
                        "SELECT principal_id FROM competition.roster_members "
                        "WHERE roster_id = :rid AND state = 'active'"
                    ),
                    {"rid": UUID(str(roster.id))},
                )
            ).all()
            if len(existing_members) >= int(roster.target_size):
                raise HTTPException(status_code=409, detail="roster_full")

            for em in existing_members:
                blocked = (
                    await session.execute(
                        text("SELECT challenges.is_blocked_pair(:a, :b)"),
                        {"a": actor.subject, "b": UUID(str(em.principal_id))},
                    )
                ).scalar_one()
                if blocked:
                    raise HTTPException(status_code=403, detail="blocked_pair_forbidden")

            try:
                await session.execute(
                    text(
                        "INSERT INTO competition.roster_members "
                        "(id, roster_id, circle_id, week_start, principal_id, state, joined_at) "
                        "VALUES (:id, :rid, :cid, :ws, :pid, 'active', :ts)"
                    ),
                    {
                        "id": uuid4(),
                        "rid": UUID(str(roster.id)),
                        "cid": UUID(str(roster.circle_id)),
                        "ws": roster.week_start,
                        "pid": actor.subject,
                        "ts": now,
                    },
                )
            except IntegrityError as exc:
                raise HTTPException(status_code=409, detail="already_enrolled_for_week") from exc

            if len(existing_members) + 1 == int(roster.target_size):
                await session.execute(
                    text("UPDATE competition.week_rosters SET status = 'eligible' WHERE id = :rid"),
                    {"rid": UUID(str(roster.id))},
                )

        await session.execute(
            text(
                "UPDATE competition.team_invites SET status = :st, decided_at = :ts WHERE id = :iid"
            ),
            {"st": new_status, "ts": now, "iid": invite_id},
        )
        return TeamInviteView(
            invite_id=UUID(str(inv.id)),
            roster_id=UUID(str(inv.roster_id)),
            team_id=UUID(str(roster.team_id)),
            circle_id=UUID(str(inv.circle_id)),
            week_start=inv.week_start,
            format=roster.format,
            team_name=team.name,
            inviter_id=UUID(str(inv.inviter_id)),
            status=new_status,
            created_at=inv.created_at,
            decided_at=now,
        )


async def lock_week_rosters(
    session: AsyncSession,
    *,
    circle_id: UUID,
    week_start: date,
    as_of: datetime | None = None,
) -> tuple[int, int]:
    """Lock eligible rosters with their denominator; mark incomplete rosters ineligible."""
    ts = as_of or datetime.now(UTC)
    await session.execute(text("SELECT set_config('rise.scope', 'worker:competition', true)"))
    rosters = (
        await session.execute(
            text(
                "SELECT id, target_size, status FROM competition.week_rosters "
                "WHERE circle_id = :cid AND week_start = :ws FOR UPDATE"
            ),
            {"cid": circle_id, "ws": week_start},
        )
    ).all()
    locked_count = 0
    ineligible_count = 0
    for r in rosters:
        rid = UUID(str(r.id))
        if r.status == "locked":
            continue
        active_cnt = int(
            (
                await session.execute(
                    text(
                        "SELECT COUNT(*) FROM competition.roster_members "
                        "WHERE roster_id = :rid AND state = 'active'"
                    ),
                    {"rid": rid},
                )
            ).scalar_one()
        )
        if r.status == "eligible" and active_cnt == int(r.target_size) and active_cnt >= 2:
            await session.execute(
                text(
                    "UPDATE competition.week_rosters "
                    "SET status = 'locked', locked_denominator = :denom, locked_at = :ts "
                    "WHERE id = :rid"
                ),
                {"denom": active_cnt, "ts": ts, "rid": rid},
            )
            locked_count += 1
        else:
            await session.execute(
                text("UPDATE competition.week_rosters SET status = 'ineligible' WHERE id = :rid"),
                {"rid": rid},
            )
            ineligible_count += 1
        await session.execute(
            text(
                "UPDATE competition.team_invites "
                "SET status = 'expired', decided_at = COALESCE(decided_at, :ts) "
                "WHERE roster_id = :rid AND status = 'pending'"
            ),
            {"rid": rid, "ts": ts},
        )
    return locked_count, ineligible_count


async def withdraw_member_from_rosters(
    session: AsyncSession,
    *,
    circle_id: UUID,
    principal_id: UUID,
    as_of: datetime | None = None,
) -> int:
    """Withdraw a departing/deleted member without shrinking locked_denominator."""
    ts = as_of or datetime.now(UTC)
    await session.execute(text("SELECT set_config('rise.scope', 'worker:competition', true)"))
    rows = (
        await session.execute(
            text(
                "UPDATE competition.roster_members "
                "SET state = 'withdrawn', withdrawn_at = :ts "
                "WHERE circle_id = :cid AND principal_id = :pid AND state = 'active' "
                "RETURNING id"
            ),
            {"cid": circle_id, "pid": principal_id, "ts": ts},
        )
    ).all()
    return len(rows)


async def recompute_format_standings(
    session: AsyncSession,
    *,
    circle_id: UUID,
    week_id: UUID,
    week_start: date,
    revision: int,
    provisional: bool,
    as_of: datetime | None = None,
) -> None:
    """Compute exact rational pair & team standings for locked rosters."""
    ts = as_of or datetime.now(UTC)
    week_end = week_start + timedelta(days=6)
    await session.execute(text("SELECT set_config('rise.scope', 'worker:competition', true)"))

    rosters = (
        await session.execute(
            text(
                "SELECT id, format, locked_denominator "
                "FROM competition.week_rosters "
                "WHERE circle_id = :cid AND week_start = :ws AND status = 'locked'"
            ),
            {"cid": circle_id, "ws": week_start},
        )
    ).all()

    for fmt in ("pair", "team"):
        entries: list[tuple[UUID, int, int, Fraction]] = []
        for r in rosters:
            if r.format != fmt or r.locked_denominator is None:
                continue
            rid = UUID(str(r.id))
            denom = int(r.locked_denominator)
            score_row = (
                await session.execute(
                    text(
                        "SELECT active_count, total_score "
                        "FROM competition.fetch_roster_member_scores(:rid, :cid, :ws, :we)"
                    ),
                    {"rid": rid, "cid": circle_id, "ws": week_start, "we": week_end},
                )
            ).one()
            num = int(score_row.total_score)
            entries.append((rid, num, denom, Fraction(num, denom)))

        entries.sort(key=lambda item: (-item[3], str(item[0])))

        dense_rank = 0
        prev_ratio: Fraction | None = None
        for rid, num, denom, ratio in entries:
            if prev_ratio is None or ratio != prev_ratio:
                dense_rank += 1
                prev_ratio = ratio
            display = round(num / denom, 2)
            await session.execute(
                text(
                    "INSERT INTO competition.team_standings "
                    "(id, week_id, circle_id, roster_id, format, revision, numerator, "
                    " denominator, display_score, rank, provisional, created_at) "
                    "VALUES (:id, :wid, :cid, :rid, :fmt, :rev, :num, :den, :disp, :rk, :prov, :ts)"
                ),
                {
                    "id": uuid4(),
                    "wid": week_id,
                    "cid": circle_id,
                    "rid": rid,
                    "fmt": fmt,
                    "rev": revision,
                    "num": num,
                    "den": denom,
                    "disp": display,
                    "rk": dense_rank,
                    "prov": provisional,
                    "ts": ts,
                },
            )
