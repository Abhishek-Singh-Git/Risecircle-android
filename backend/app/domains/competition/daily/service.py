"""S57 usage bonus calculation and daily score service."""

from __future__ import annotations

from datetime import UTC, date, datetime
from uuid import UUID, uuid4

from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db.runtime import Database
from app.core.security.context import Actor, scoped
from app.domains.competition.daily.wire import DailyScoreView

MAX_USAGE_WINDOW_SECONDS = 21_600  # 360 minutes


def compute_usage_bonus(
    observed_seconds: int | None,
    *,
    complete: bool,
    day_closed: bool,
) -> int | None:
    """floor(30 * max(0, 21600 - observed_seconds) / 21600) for complete closed days."""
    if not day_closed or not complete or observed_seconds is None:
        return None
    if observed_seconds < 0 or observed_seconds > 86_400:
        raise ValueError("impossible_observed_seconds")
    return (30 * max(0, MAX_USAGE_WINDOW_SECONDS - observed_seconds)) // MAX_USAGE_WINDOW_SECONDS


async def apply_daily_usage_observation(
    session: AsyncSession,
    *,
    member_id: UUID,
    circle_id: UUID,
    local_date: date,
    observation_revision: int,
    observed_seconds: int | None,
    complete: bool,
    day_closed: bool,
    now: datetime | None = None,
) -> int | None:
    ts = now or datetime.now(UTC)
    await session.execute(text("SELECT set_config('rise.scope', 'worker:competition', true)"))
    await session.execute(
        text("SELECT pg_advisory_xact_lock(hashtext(:key))"),
        {"key": f"comp:{member_id}"},
    )
    await session.execute(
        text(
            "INSERT INTO competition.member_days (id, circle_id, principal_id, local_date) "
            "VALUES (:id, :cid, :pid, :ldate) "
            "ON CONFLICT (circle_id, principal_id, local_date) DO NOTHING"
        ),
        {"id": uuid4(), "cid": circle_id, "pid": member_id, "ldate": local_date},
    )
    row = (
        await session.execute(
            text(
                "SELECT id, win_points, observation_revision, usage_points "
                "FROM competition.member_days "
                "WHERE circle_id = :cid AND principal_id = :pid AND local_date = :ldate "
                "FOR UPDATE"
            ),
            {"cid": circle_id, "pid": member_id, "ldate": local_date},
        )
    ).one()
    if observation_revision <= int(row.observation_revision):
        return int(row.usage_points) if row.usage_points is not None else None

    bonus = compute_usage_bonus(observed_seconds, complete=complete, day_closed=day_closed)
    avail = bonus is not None
    total = int(row.win_points) + (bonus or 0)
    await session.execute(
        text(
            "UPDATE competition.member_days "
            "SET observation_revision = :orev, usage_available = :avail, "
            "    usage_points = :up, total_points = :tot, "
            "    closed_at = CASE WHEN :closed THEN COALESCE(closed_at, :ts) ELSE closed_at END, "
            "    revision = revision + 1, updated_at = :ts "
            "WHERE id = :mid"
        ),
        {
            "orev": observation_revision,
            "avail": avail,
            "up": bonus,
            "tot": total,
            "closed": day_closed,
            "ts": ts,
            "mid": UUID(str(row.id)),
        },
    )
    return bonus


async def get_my_daily_score(
    db: Database,
    *,
    actor: Actor,
    circle_id: UUID,
    score_date: date,
) -> DailyScoreView:
    async with scoped(db, actor, "competition.daily.read", circle_id) as session:
        is_mem = (
            await session.execute(
                text("SELECT challenges.is_circle_member(:cid, :pid)"),
                {"cid": circle_id, "pid": actor.subject},
            )
        ).scalar_one()
        if not is_mem:
            raise HTTPException(status_code=403, detail="not_circle_member")

        row = (
            await session.execute(
                text(
                    "SELECT id, win_points, usage_available, usage_points, "
                    "total_points, revision, closed_at "
                    "FROM competition.member_days "
                    "WHERE circle_id = :cid AND principal_id = :pid AND local_date = :ldate"
                ),
                {"cid": circle_id, "pid": actor.subject, "ldate": score_date},
            )
        ).first()
        if row is None:
            return DailyScoreView(
                date=score_date,
                circle_id=circle_id,
                wins=0,
                win_points=0,
                usage_available=False,
                usage_points=None,
                total=0,
                version=0,
                provisional=True,
            )

        wins = (
            await session.execute(
                text(
                    "SELECT count(*) FROM competition.counted_attempts WHERE member_day_id = :mid"
                ),
                {"mid": UUID(str(row.id))},
            )
        ).scalar_one()
        win_pts = int(row.win_points)
        usage_pts = int(row.usage_points) if row.usage_points is not None else None
        total = max(int(row.total_points), win_pts + (usage_pts or 0))
        return DailyScoreView(
            date=score_date,
            circle_id=circle_id,
            wins=int(wins),
            win_points=win_pts,
            usage_available=bool(row.usage_available),
            usage_points=usage_pts,
            total=min(60, total),
            version=int(row.revision),
            provisional=row.closed_at is None,
        )
