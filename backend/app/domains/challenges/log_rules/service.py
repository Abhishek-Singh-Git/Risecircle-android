"""S52 deterministic log-rule evaluation & compensating re-evaluation."""

from __future__ import annotations

from collections import defaultdict
from datetime import UTC, date, datetime
from uuid import UUID, uuid4

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db.runtime import Database
from app.domains.challenges.resolution.service import settle_attempt_result


async def evaluate_attempt_logs(
    session: AsyncSession,
    *,
    attempt_id: UUID,
    as_of: datetime,
) -> str:
    """Evaluate a single log_rule attempt deterministically under owner lock."""
    att = (
        await session.execute(
            text(
                "SELECT a.id, a.circle_id, a.participant_id, a.reviewer_id, a.mode, "
                "a.state, a.version, a.bound_goal_id, a.deadline, a.decided_at, c.log_rule "
                "FROM challenges.challenge_attempts a "
                "JOIN challenges.challenges c ON c.id = a.challenge_id "
                "WHERE a.id = :aid FOR UPDATE OF a"
            ),
            {"aid": attempt_id},
        )
    ).first()
    if att is None or str(att.mode) != "log_rule":
        return "skipped"

    cur_state = str(att.state)
    if cur_state in {"declined", "expired", "voided"}:
        return cur_state

    owner_id = UUID(str(att.participant_id))
    goal_id = UUID(str(att.bound_goal_id)) if att.bound_goal_id is not None else None
    rule = att.log_rule or {}
    target_amount = int(rule.get("target_amount", 0))
    deadline: datetime = att.deadline
    decided_at: datetime | None = att.decided_at

    if goal_id is None or decided_at is None or target_amount <= 0:
        if as_of >= deadline and cur_state in {"invited", "accepted"}:
            await settle_attempt_result(
                session,
                attempt_id=attempt_id,
                from_state=cur_state,
                current_version=int(att.version),
                outcome="failed",
                reason="log_rule_unmet",
                source="log_rule",
                actor_id=None,
                resolved_at=deadline,
                qualification_date=None,
                purge_media=False,
            )
            return "failed"
        return cur_state

    required_unit = str(rule.get("required_unit", "minutes"))
    logs = (
        await session.execute(
            text(
                "SELECT id, local_date, amount, version "
                "FROM challenges.fetch_eligible_goal_logs("
                ":owner, :gid, :unit, :decided, :deadline, :aid)"
            ),
            {
                "owner": owner_id,
                "gid": goal_id,
                "unit": required_unit,
                "decided": decided_at,
                "deadline": deadline,
                "aid": attempt_id,
            },
        )
    ).all()

    by_date: dict[date, list[tuple[UUID, int, int]]] = defaultdict(list)
    for row in logs:
        by_date[row.local_date].append((UUID(str(row.id)), int(row.amount), int(row.version)))

    qualifying_date: date | None = None
    qualifying_logs: list[tuple[UUID, int, int]] = []
    for d in sorted(by_date):
        total = sum(item[1] for item in by_date[d])
        if total >= target_amount:
            qualifying_date = d
            qualifying_logs = by_date[d]
            break

    if qualifying_date is not None:
        # Release any stale evidence for this attempt then consume qualifying logs
        await session.execute(
            text(
                "UPDATE challenges.log_evidence "
                "SET status = 'released', released_at = :now "
                "WHERE attempt_id = :aid AND status = 'consumed'"
            ),
            {"aid": attempt_id, "now": as_of},
        )
        for log_id, amt, lver in qualifying_logs:
            await session.execute(
                text(
                    "INSERT INTO challenges.log_evidence "
                    "(id, attempt_id, owner_id, log_id, log_version, local_date, amount, status) "
                    "VALUES (:id, :aid, :owner, :lid, :lver, :ldate, :amt, 'consumed')"
                ),
                {
                    "id": uuid4(),
                    "aid": attempt_id,
                    "owner": owner_id,
                    "lid": log_id,
                    "lver": lver,
                    "ldate": qualifying_date,
                    "amt": amt,
                },
            )
        if as_of >= deadline:
            if cur_state != "passed":
                await settle_attempt_result(
                    session,
                    attempt_id=attempt_id,
                    from_state=cur_state,
                    current_version=int(att.version),
                    outcome="passed",
                    reason="log_rule_met",
                    source="log_rule",
                    actor_id=None,
                    resolved_at=deadline,
                    qualification_date=qualifying_date,
                    purge_media=False,
                )
            return "passed"
        return "evaluating_logs"

    # Threshold not met: release any prior consumed evidence (compensating re-evaluation!)
    await session.execute(
        text(
            "UPDATE challenges.log_evidence "
            "SET status = 'released', released_at = :now "
            "WHERE attempt_id = :aid AND status = 'consumed'"
        ),
        {"aid": attempt_id, "now": as_of},
    )
    if as_of >= deadline:
        if cur_state != "failed":
            await settle_attempt_result(
                session,
                attempt_id=attempt_id,
                from_state=cur_state,
                current_version=int(att.version),
                outcome="failed",
                reason="log_rule_unmet",
                source="log_rule",
                actor_id=None,
                resolved_at=deadline,
                qualification_date=None,
                purge_media=False,
            )
        return "failed"
    return "evaluating_logs"


async def reconcile_owner_log_attempts(
    db: Database,
    *,
    owner_id: UUID,
    as_of: datetime | None = None,
) -> list[str]:
    ts = as_of or datetime.now(UTC)
    results: list[str] = []
    async with db.transaction() as session:
        await session.execute(
            text(
                "SELECT set_config('rise.scope', 'worker:challenges', true), "
                "set_config('rise.actor', :actor, true)"
            ),
            {"actor": str(owner_id)},
        )
        await session.execute(
            text("SELECT pg_advisory_xact_lock(hashtext(:key))"),
            {"key": f"log_eval:{owner_id}"},
        )
        rows = (
            await session.execute(
                text(
                    "SELECT id FROM challenges.challenge_attempts "
                    "WHERE participant_id = :owner AND mode = 'log_rule' "
                    "  AND state IN ('accepted', 'passed', 'failed') "
                    "ORDER BY deadline ASC, id ASC"
                ),
                {"owner": owner_id},
            )
        ).all()
        for row in rows:
            results.append(
                await evaluate_attempt_logs(session, attempt_id=UUID(str(row.id)), as_of=ts)
            )
    return results
