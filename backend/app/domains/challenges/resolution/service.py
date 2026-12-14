"""S51 shared result writer, human review voting, and due timeout settlement."""

from __future__ import annotations

from datetime import UTC, date, datetime
from typing import cast
from uuid import UUID, uuid4

from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db.runtime import Database
from app.core.security.context import Actor, scoped
from app.domains.challenges.resolution.wire import (
    AttemptResultView,
    ResultOutcome,
    ResultSource,
)


def _as_outcome(raw: str) -> ResultOutcome:
    return cast(ResultOutcome, raw)


def _as_source(raw: str) -> ResultSource:
    return cast(ResultSource, raw)


async def settle_attempt_result(
    session: AsyncSession,
    *,
    attempt_id: UUID,
    from_state: str,
    current_version: int,
    outcome: ResultOutcome,
    reason: str,
    source: ResultSource,
    actor_id: UUID | None,
    resolved_at: datetime,
    qualification_date: date | None,
    purge_media: bool = True,
) -> AttemptResultView:
    new_version = current_version + 1
    await session.execute(
        text(
            "UPDATE challenges.challenge_attempts "
            "SET state = :state, version = :ver, settled_at = :ts "
            "WHERE id = :aid"
        ),
        {"aid": attempt_id, "state": outcome, "ver": new_version, "ts": resolved_at},
    )
    await session.execute(
        text(
            "INSERT INTO challenges.attempt_history "
            "(id, attempt_id, version, from_state, to_state, event_name, actor_id) "
            "VALUES (:id, :aid, :ver, :from_s, :to_s, :ev, :actor)"
        ),
        {
            "id": uuid4(),
            "aid": attempt_id,
            "ver": new_version,
            "from_s": from_state,
            "to_s": outcome,
            "ev": source,
            "actor": actor_id,
        },
    )
    await session.execute(
        text(
            "UPDATE challenges.submissions SET resolved_at = :ts "
            "WHERE attempt_id = :aid AND resolved_at IS NULL"
        ),
        {"aid": attempt_id, "ts": resolved_at},
    )
    existing = (
        await session.execute(
            text("SELECT revision FROM challenges.attempt_results WHERE attempt_id = :aid"),
            {"aid": attempt_id},
        )
    ).first()
    rev = (int(existing.revision) + 1) if existing is not None else 1
    if existing is None:
        await session.execute(
            text(
                "INSERT INTO challenges.attempt_results "
                "(attempt_id, outcome, reason, source, revision, qualification_date, resolved_at) "
                "VALUES (:aid, :out, :rsn, :src, :rev, :qdate, :ts)"
            ),
            {
                "aid": attempt_id,
                "out": outcome,
                "rsn": reason,
                "src": source,
                "rev": rev,
                "qdate": qualification_date,
                "ts": resolved_at,
            },
        )
    else:
        await session.execute(
            text(
                "UPDATE challenges.attempt_results "
                "SET outcome = :out, reason = :rsn, source = :src, "
                "revision = :rev, qualification_date = :qdate, resolved_at = :ts "
                "WHERE attempt_id = :aid"
            ),
            {
                "aid": attempt_id,
                "out": outcome,
                "rsn": reason,
                "src": source,
                "rev": rev,
                "qdate": qualification_date,
                "ts": resolved_at,
            },
        )
    await session.execute(
        text(
            "INSERT INTO challenges.result_revisions "
            "(id, attempt_id, revision, outcome, reason, source, actor_id) "
            "VALUES (:id, :aid, :rev, :out, :rsn, :src, :actor)"
        ),
        {
            "id": uuid4(),
            "aid": attempt_id,
            "rev": rev,
            "out": outcome,
            "rsn": reason,
            "src": source,
            "actor": actor_id,
        },
    )
    if purge_media:
        await session.execute(
            text("SELECT challenges.enqueue_media_purge_on_resolve(:aid, :ts)"),
            {"aid": attempt_id, "ts": resolved_at},
        )

    return AttemptResultView(
        attempt_id=attempt_id,
        outcome=outcome,
        reason=reason,
        source=source,
        revision=rev,
        qualification_date=qualification_date,
        resolved_at=resolved_at,
    )


async def submit_human_review(
    db: Database,
    *,
    actor: Actor,
    attempt_id: UUID,
    verdict: str,
    expected_version: int,
) -> AttemptResultView:
    async with scoped(db, actor, "challenges.attempt.review", attempt_id) as session:
        db_now: datetime = (await session.execute(text("SELECT clock_timestamp()"))).scalar_one()

        att = (
            await session.execute(
                text(
                    "SELECT id, circle_id, participant_id, reviewer_id, state, version "
                    "FROM challenges.challenge_attempts WHERE id = :aid FOR UPDATE"
                ),
                {"aid": attempt_id},
            )
        ).first()
        if att is None:
            raise HTTPException(status_code=404, detail="attempt_not_found")
        if UUID(str(att.reviewer_id)) != actor.subject:
            raise HTTPException(status_code=403, detail="not_attempt_reviewer")

        cur_state = str(att.state)
        cur_version = int(att.version)

        # Already settled: return authoritative result if version matches, else 409 reload
        if cur_state in {"passed", "unreviewed_pass", "failed", "voided"}:
            res = (
                await session.execute(
                    text(
                        "SELECT attempt_id, outcome, reason, source, revision, "
                        "qualification_date, resolved_at "
                        "FROM challenges.attempt_results WHERE attempt_id = :aid"
                    ),
                    {"aid": attempt_id},
                )
            ).first()
            if res is not None and cur_version == expected_version:
                return AttemptResultView(
                    attempt_id=attempt_id,
                    outcome=_as_outcome(str(res.outcome)),
                    reason=str(res.reason),
                    source=_as_source(str(res.source)),
                    revision=int(res.revision),
                    qualification_date=res.qualification_date,
                    resolved_at=res.resolved_at,
                )
            raise HTTPException(status_code=409, detail="attempt_already_settled")

        if cur_version != expected_version:
            raise HTTPException(status_code=409, detail="version_conflict")
        if cur_state != "waiting_review":
            raise HTTPException(status_code=409, detail="attempt_not_waiting_review")

        # Check eligibility & blocks
        eligible = (
            await session.execute(
                text(
                    "SELECT challenges.is_circle_member(:cid, :rev) "
                    "AND challenges.is_circle_member(:cid, :part) "
                    "AND NOT challenges.is_blocked_pair(:part, :rev)"
                ),
                {
                    "cid": UUID(str(att.circle_id)),
                    "rev": actor.subject,
                    "part": UUID(str(att.participant_id)),
                },
            )
        ).scalar_one()
        if not eligible:
            return await settle_attempt_result(
                session,
                attempt_id=attempt_id,
                from_state=cur_state,
                current_version=cur_version,
                outcome="voided",
                reason="eligibility_lost",
                source="system_void",
                actor_id=actor.subject,
                resolved_at=db_now,
                qualification_date=None,
            )

        sub = (
            await session.execute(
                text(
                    "SELECT review_due_at FROM challenges.submissions "
                    "WHERE attempt_id = :aid FOR UPDATE"
                ),
                {"aid": attempt_id},
            )
        ).first()
        if sub is None:
            raise HTTPException(status_code=409, detail="submission_missing")

        # At equality (>=), deadline wins -> unreviewed_pass
        if db_now >= sub.review_due_at:
            return await settle_attempt_result(
                session,
                attempt_id=attempt_id,
                from_state=cur_state,
                current_version=cur_version,
                outcome="unreviewed_pass",
                reason="review_timeout",
                source="review_timeout",
                actor_id=None,
                resolved_at=sub.review_due_at,
                qualification_date=sub.review_due_at.date(),
            )

        viewed = (
            await session.execute(
                text("SELECT challenges.has_confirmed_view(:aid)"),
                {"aid": attempt_id},
            )
        ).scalar_one()
        if not viewed:
            raise HTTPException(status_code=409, detail="view_not_confirmed")

        outcome: ResultOutcome = "passed" if verdict == "pass" else "failed"
        reason = "reviewer_pass" if verdict == "pass" else "reviewer_fail"
        return await settle_attempt_result(
            session,
            attempt_id=attempt_id,
            from_state=cur_state,
            current_version=cur_version,
            outcome=outcome,
            reason=reason,
            source="human_review",
            actor_id=actor.subject,
            resolved_at=db_now,
            qualification_date=db_now.date() if outcome == "passed" else None,
        )


async def settle_due_reviews(db: Database, *, now: datetime | None = None) -> int:
    ts = now or datetime.now(UTC)
    settled = 0
    async with db.transaction() as session:
        await session.execute(text("SELECT set_config('rise.scope', 'worker:challenges', true)"))
        rows = (
            await session.execute(
                text(
                    "SELECT a.id AS attempt_id, a.state, a.version, s.review_due_at "
                    "FROM challenges.submissions s "
                    "JOIN challenges.challenge_attempts a ON a.id = s.attempt_id "
                    "WHERE s.resolved_at IS NULL AND a.state = 'waiting_review' "
                    "AND s.review_due_at <= :now "
                    "FOR UPDATE OF a SKIP LOCKED"
                ),
                {"now": ts},
            )
        ).all()
        for row in rows:
            await settle_attempt_result(
                session,
                attempt_id=UUID(str(row.attempt_id)),
                from_state=str(row.state),
                current_version=int(row.version),
                outcome="unreviewed_pass",
                reason="review_timeout",
                source="review_timeout",
                actor_id=None,
                resolved_at=row.review_due_at,
                qualification_date=row.review_due_at.date(),
            )
            settled += 1
    return settled
