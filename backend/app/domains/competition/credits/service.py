"""S56 best-three wins, XP, and badge reconciliation service."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from uuid import UUID, uuid4

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession


@dataclass(frozen=True, slots=True)
class DayReconcileResult:
    counted_ids: list[UUID]
    win_points: int
    xp_delta: int
    revision: int
    xp_total: int
    verified_win_count: int


async def reconcile_day(
    session: AsyncSession,
    *,
    member_id: UUID,
    circle_id: UUID,
    local_date: date,
    cause_id: UUID,
) -> DayReconcileResult:
    """Rebuild top-3 wins for (circle, member, local_date) and update XP/badges."""
    await session.execute(text("SELECT set_config('rise.scope', 'worker:competition', true)"))
    await session.execute(
        text("SELECT pg_advisory_xact_lock(hashtext(:key))"),
        {"key": f"comp:{member_id}"},
    )

    # Skip deleting or tombstoned principals so scheduled credits cannot recreate rows.
    is_active = (
        await session.execute(
            text("SELECT competition.is_principal_active(:pid)"),
            {"pid": member_id},
        )
    ).scalar_one_or_none()
    if not is_active:
        return DayReconcileResult(
            counted_ids=[],
            win_points=0,
            xp_delta=0,
            revision=0,
            xp_total=0,
            verified_win_count=0,
        )

    # Ensure member_day row exists and lock it
    day = await session.execute(
        text(
            "INSERT INTO competition.member_days (id, circle_id, principal_id, local_date) "
            "VALUES (:id, :cid, :pid, :ldate) "
            "ON CONFLICT (circle_id, principal_id, local_date) DO NOTHING"
        ),
        {"id": uuid4(), "cid": circle_id, "pid": member_id, "ldate": local_date},
    )
    _ = day
    mday = (
        await session.execute(
            text(
                "SELECT id, win_points, revision FROM competition.member_days "
                "WHERE circle_id = :cid AND principal_id = :pid AND local_date = :ldate "
                "FOR UPDATE"
            ),
            {"cid": circle_id, "pid": member_id, "ldate": local_date},
        )
    ).one()
    mday_id = UUID(str(mday.id))
    old_win_points = int(mday.win_points)
    cur_rev = int(mday.revision)

    eligible = (
        await session.execute(
            text(
                "SELECT attempt_id, outcome FROM "
                "competition.fetch_day_eligible_passes(:cid, :pid, :ldate)"
            ),
            {"cid": circle_id, "pid": member_id, "ldate": local_date},
        )
    ).all()
    best_3 = eligible[:3]

    # Replace counted_attempts for this member_day cleanly
    await session.execute(
        text("DELETE FROM competition.counted_attempts WHERE member_day_id = :mid"),
        {"mid": mday_id},
    )
    new_win_points = 0
    counted_ids: list[UUID] = []
    for slot_idx, row in enumerate(best_3, start=1):
        aid = UUID(str(row.attempt_id))
        outcome = str(row.outcome)
        pts = 10 if outcome == "passed" else 5
        new_win_points += pts
        counted_ids.append(aid)
        await session.execute(
            text(
                "INSERT INTO competition.counted_attempts "
                "(id, member_day_id, slot, attempt_id, outcome, points) "
                "VALUES (:id, :mid, :slot, :aid, :out, :pts)"
            ),
            {
                "id": uuid4(),
                "mid": mday_id,
                "slot": slot_idx,
                "aid": aid,
                "out": outcome,
                "pts": pts,
            },
        )

    delta_win = new_win_points - old_win_points
    new_rev = cur_rev + 1
    if delta_win != 0:
        await session.execute(
            text(
                "UPDATE competition.member_days "
                "SET win_points = :pts, "
                "    total_points = :pts + COALESCE(usage_points, 0), "
                "    revision = :rev, updated_at = now() "
                "WHERE id = :mid"
            ),
            {"pts": new_win_points, "rev": new_rev, "mid": mday_id},
        )
        for comp in ("win_points", "xp"):
            await session.execute(
                text(
                    "INSERT INTO competition.credit_entries "
                    "(id, source_revision, member_day_id, component, adjustment_key, delta) "
                    "VALUES (:id, :rev, :mid, :comp, :akey, :delta) "
                    "ON CONFLICT (source_revision, member_day_id, component, adjustment_key) "
                    "DO NOTHING"
                ),
                {
                    "id": uuid4(),
                    "rev": new_rev,
                    "mid": mday_id,
                    "comp": comp,
                    "akey": str(cause_id),
                    "delta": delta_win,
                },
            )
    else:
        new_rev = cur_rev

    # Recompute authoritative lifetime XP & verified count from counted_attempts
    totals = (
        await session.execute(
            text(
                "SELECT COALESCE(SUM(ca.points), 0) AS xp_total, "
                "       COALESCE(COUNT(*) FILTER (WHERE ca.outcome = 'passed'), 0) AS vcount "
                "FROM competition.counted_attempts ca "
                "JOIN competition.member_days md ON md.id = ca.member_day_id "
                "WHERE md.principal_id = :pid"
            ),
            {"pid": member_id},
        )
    ).one()
    xp_total = int(totals.xp_total)
    verified_count = int(totals.vcount)

    await session.execute(
        text(
            "INSERT INTO competition.xp_balances "
            "(principal_id, xp_total, verified_win_count, updated_at) "
            "VALUES (:pid, :xp, :vc, now()) "
            "ON CONFLICT (principal_id) DO UPDATE "
            "SET xp_total = EXCLUDED.xp_total, "
            "    verified_win_count = EXCLUDED.verified_win_count, "
            "    updated_at = now()"
        ),
        {"pid": member_id, "xp": xp_total, "vc": verified_count},
    )

    for threshold, code in ((1, "first_verified_win"), (10, "tenth_verified_win")):
        if verified_count >= threshold:
            await session.execute(
                text(
                    "INSERT INTO competition.badge_grants (id, principal_id, badge_code) "
                    "VALUES (:id, :pid, :code) "
                    "ON CONFLICT (principal_id, badge_code) DO UPDATE SET revoked_at = NULL"
                ),
                {"id": uuid4(), "pid": member_id, "code": code},
            )
        else:
            await session.execute(
                text(
                    "UPDATE competition.badge_grants SET revoked_at = now() "
                    "WHERE principal_id = :pid AND badge_code = :code AND revoked_at IS NULL"
                ),
                {"pid": member_id, "code": code},
            )

    return DayReconcileResult(
        counted_ids=counted_ids,
        win_points=new_win_points,
        xp_delta=delta_win,
        revision=new_rev,
        xp_total=xp_total,
        verified_win_count=verified_count,
    )
