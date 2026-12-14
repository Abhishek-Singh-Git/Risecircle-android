"""S58 weekly standings recomputation (dense ranks) and lifetime progression."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from typing import Literal
from uuid import UUID, uuid4

from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db.runtime import Database
from app.core.security.context import Actor, scoped
from app.domains.competition.teams.service import recompute_format_standings
from app.domains.competition.teams.wire import TeamStandingEntryView
from app.domains.competition.weeks.wire import (
    BadgeGrantView,
    ProgressionView,
    RankingsResponse,
    StandingEntryView,
    WeeksListResponse,
    WeekSummaryView,
)


def monday_for(d: date) -> date:
    return d - timedelta(days=d.weekday())


def iso_week_key(d: date) -> str:
    iso = d.isocalendar()
    return f"{iso.year}-W{iso.week:02d}"


async def recompute_week_standings(
    session: AsyncSession,
    *,
    circle_id: UUID,
    week_start: date,
    provisional: bool = True,
    as_of: datetime | None = None,
) -> int:
    """Append a new immutable standing revision with dense ranks (1, 1, 2)."""
    ts = as_of or datetime.now(UTC)
    await session.execute(text("SELECT set_config('rise.scope', 'worker:competition', true)"))

    wkey = iso_week_key(week_start)
    await session.execute(
        text(
            "INSERT INTO competition.competition_weeks "
            "(id, circle_id, week_start, week_key, revision, provisional) "
            "VALUES (:id, :cid, :ws, :wk, 0, :prov) "
            "ON CONFLICT (circle_id, week_start) DO NOTHING"
        ),
        {"id": uuid4(), "cid": circle_id, "ws": week_start, "wk": wkey, "prov": provisional},
    )
    week_row = (
        await session.execute(
            text(
                "SELECT id, revision FROM competition.competition_weeks "
                "WHERE circle_id = :cid AND week_start = :ws FOR UPDATE"
            ),
            {"cid": circle_id, "ws": week_start},
        )
    ).one()
    week_id = UUID(str(week_row.id))
    new_rev = int(week_row.revision) + 1

    week_end = week_start + timedelta(days=6)
    members = (
        await session.execute(
            text(
                "SELECT principal_id, score "
                "FROM competition.fetch_week_member_scores(:cid, :ws, :we)"
            ),
            {"cid": circle_id, "ws": week_start, "we": week_end},
        )
    ).all()

    dense_rank = 0
    prev_score: int | None = None
    for row in members:
        pid = UUID(str(row.principal_id))
        sc = min(420, int(row.score))
        if prev_score is None or sc != prev_score:
            dense_rank += 1
            prev_score = sc
        await session.execute(
            text(
                "INSERT INTO competition.standings "
                "(id, week_id, principal_id, revision, score, rank, provisional, created_at) "
                "VALUES (:id, :wid, :pid, :rev, :sc, :rk, :prov, :ts)"
            ),
            {
                "id": uuid4(),
                "wid": week_id,
                "pid": pid,
                "rev": new_rev,
                "sc": sc,
                "rk": dense_rank,
                "prov": provisional,
                "ts": ts,
            },
        )

    await recompute_format_standings(
        session,
        circle_id=circle_id,
        week_id=week_id,
        week_start=week_start,
        revision=new_rev,
        provisional=provisional,
        as_of=ts,
    )

    await session.execute(
        text(
            "UPDATE competition.competition_weeks "
            "SET revision = :rev, provisional = :prov, "
            "    closed_at = CASE WHEN NOT :prov THEN COALESCE(closed_at, :ts) ELSE closed_at END "
            "WHERE id = :wid"
        ),
        {"rev": new_rev, "prov": provisional, "ts": ts, "wid": week_id},
    )
    return new_rev


async def get_circle_rankings(
    db: Database,
    *,
    actor: Actor,
    circle_id: UUID,
    week_start: date | None = None,
    fmt: Literal["individual", "pair", "team"] = "individual",
) -> RankingsResponse:
    target_ws = monday_for(week_start or datetime.now(UTC).date())
    async with scoped(db, actor, "competition.rankings.read", circle_id) as session:
        is_mem = (
            await session.execute(
                text("SELECT challenges.is_circle_member(:cid, :pid)"),
                {"cid": circle_id, "pid": actor.subject},
            )
        ).scalar_one()
        if not is_mem:
            raise HTTPException(status_code=403, detail="not_circle_member")

        week = (
            await session.execute(
                text(
                    "SELECT id, week_start, week_key, revision, provisional "
                    "FROM competition.competition_weeks "
                    "WHERE circle_id = :cid AND week_start = :ws"
                ),
                {"cid": circle_id, "ws": target_ws},
            )
        ).first()
        if week is None:
            return RankingsResponse(
                circle_id=circle_id,
                week_start=target_ws,
                week_key=iso_week_key(target_ws),
                revision=0,
                provisional=True,
                format=fmt,
                entries=[],
                team_entries=[],
            )

        if fmt in ("pair", "team"):
            team_rows = (
                await session.execute(
                    text(
                        "SELECT ts.roster_id, wr.team_id, t.name AS team_name, "
                        "       ts.rank, ts.display_score, ts.numerator, ts.denominator "
                        "FROM competition.team_standings ts "
                        "JOIN competition.week_rosters wr ON wr.id = ts.roster_id "
                        "JOIN competition.teams t ON t.id = wr.team_id "
                        "WHERE ts.week_id = :wid AND ts.revision = :rev AND ts.format = :fmt "
                        "ORDER BY ts.rank ASC, ts.roster_id ASC"
                    ),
                    {"wid": UUID(str(week.id)), "rev": int(week.revision), "fmt": fmt},
                )
            ).all()
            return RankingsResponse(
                circle_id=circle_id,
                week_start=week.week_start,
                week_key=str(week.week_key),
                revision=int(week.revision),
                provisional=bool(week.provisional),
                format=fmt,
                entries=[],
                team_entries=[
                    TeamStandingEntryView(
                        roster_id=UUID(str(r.roster_id)),
                        team_id=UUID(str(r.team_id)),
                        team_name=r.team_name,
                        rank=int(r.rank),
                        display_score=float(r.display_score),
                        numerator=int(r.numerator),
                        denominator=int(r.denominator),
                    )
                    for r in team_rows
                ],
            )

        rows = (
            await session.execute(
                text(
                    "SELECT s.principal_id, s.rank, s.score "
                    "FROM competition.standings s "
                    "WHERE s.week_id = :wid AND s.revision = :rev "
                    "  AND NOT challenges.is_blocked_pair(:actor, s.principal_id) "
                    "ORDER BY s.rank ASC, s.principal_id ASC"
                ),
                {"wid": UUID(str(week.id)), "rev": int(week.revision), "actor": actor.subject},
            )
        ).all()
        return RankingsResponse(
            circle_id=circle_id,
            week_start=week.week_start,
            week_key=str(week.week_key),
            revision=int(week.revision),
            provisional=bool(week.provisional),
            format="individual",
            entries=[
                StandingEntryView(
                    principal_id=UUID(str(r.principal_id)),
                    rank=int(r.rank),
                    score=int(r.score),
                )
                for r in rows
            ],
            team_entries=[],
        )


async def list_circle_weeks(
    db: Database,
    *,
    actor: Actor,
    circle_id: UUID,
) -> WeeksListResponse:
    async with scoped(db, actor, "competition.weeks.list", circle_id) as session:
        is_mem = (
            await session.execute(
                text("SELECT challenges.is_circle_member(:cid, :pid)"),
                {"cid": circle_id, "pid": actor.subject},
            )
        ).scalar_one()
        if not is_mem:
            raise HTTPException(status_code=403, detail="not_circle_member")

        rows = (
            await session.execute(
                text(
                    "SELECT week_start, week_key, revision, provisional "
                    "FROM competition.competition_weeks "
                    "WHERE circle_id = :cid ORDER BY week_start DESC"
                ),
                {"cid": circle_id},
            )
        ).all()
        return WeeksListResponse(
            weeks=[
                WeekSummaryView(
                    week_start=r.week_start,
                    week_key=str(r.week_key),
                    revision=int(r.revision),
                    provisional=bool(r.provisional),
                )
                for r in rows
            ]
        )


async def get_my_progression(db: Database, *, actor: Actor) -> ProgressionView:
    async with scoped(db, actor, "competition.progression.read", actor.subject) as session:
        bal = (
            await session.execute(
                text(
                    "SELECT xp_total, verified_win_count "
                    "FROM competition.xp_balances WHERE principal_id = :pid"
                ),
                {"pid": actor.subject},
            )
        ).first()
        badges = (
            await session.execute(
                text(
                    "SELECT badge_code, granted_at FROM competition.badge_grants "
                    "WHERE principal_id = :pid AND revoked_at IS NULL "
                    "ORDER BY granted_at ASC"
                ),
                {"pid": actor.subject},
            )
        ).all()
        return ProgressionView(
            xp_total=int(bal.xp_total) if bal is not None else 0,
            verified_win_count=int(bal.verified_win_count) if bal is not None else 0,
            badges=[
                BadgeGrantView(badge_code=str(b.badge_code), granted_at=b.granted_at)
                for b in badges
            ],
        )
