"""S54 challenge view filtering (active, pending, resolved, history)."""

from __future__ import annotations

from typing import Literal, cast
from uuid import UUID

from sqlalchemy import text

from app.core.db.runtime import Database
from app.core.security.context import Actor, scoped
from app.domains.challenges.wire import (
    AttemptState,
    AttemptView,
    ChallengeListResponse,
    ChallengeMode,
    ChallengeView,
)

ChallengeViewFilter = Literal["active", "pending", "resolved", "history"]

_STATE_GROUPS: dict[str, tuple[str, ...]] = {
    "pending": ("invited",),
    "active": ("accepted", "submitted", "waiting_review"),
    "resolved": ("declined", "passed", "unreviewed_pass", "failed", "expired", "voided"),
}


async def list_challenges_by_view(
    db: Database,
    *,
    actor: Actor,
    view: ChallengeViewFilter | None = None,
) -> ChallengeListResponse:
    async with scoped(db, actor, "challenges.list", actor.subject) as session:
        if view == "history":
            sql_stmt = text(
                "SELECT c.id AS cid, c.circle_id, c.creator_id, c.conditions, "
                "c.stakes_text, c.deadline, c.mode, "
                "a.id AS aid, a.participant_id, a.reviewer_id, a.state, "
                "a.locked_unit, a.locked_target_amount, "
                "a.version, a.bound_goal_id, a.decided_at "
                "FROM challenges.challenges c "
                "JOIN challenges.challenge_attempts a ON a.challenge_id = c.id "
                "WHERE a.archived_at IS NOT NULL "
                "ORDER BY c.created_at DESC, c.id DESC, a.created_at ASC, a.id ASC"
            )
            params: dict[str, object] = {}
        elif view in _STATE_GROUPS:
            sql_stmt = text(
                "SELECT c.id AS cid, c.circle_id, c.creator_id, c.conditions, "
                "c.stakes_text, c.deadline, c.mode, "
                "a.id AS aid, a.participant_id, a.reviewer_id, a.state, "
                "a.locked_unit, a.locked_target_amount, "
                "a.version, a.bound_goal_id, a.decided_at "
                "FROM challenges.challenges c "
                "JOIN challenges.challenge_attempts a ON a.challenge_id = c.id "
                "WHERE a.archived_at IS NULL AND a.state = ANY(:states) "
                "ORDER BY c.created_at DESC, c.id DESC, a.created_at ASC, a.id ASC"
            )
            params = {"states": list(_STATE_GROUPS[view])}
        else:
            sql_stmt = text(
                "SELECT c.id AS cid, c.circle_id, c.creator_id, c.conditions, "
                "c.stakes_text, c.deadline, c.mode, "
                "a.id AS aid, a.participant_id, a.reviewer_id, a.state, "
                "a.locked_unit, a.locked_target_amount, "
                "a.version, a.bound_goal_id, a.decided_at "
                "FROM challenges.challenges c "
                "JOIN challenges.challenge_attempts a ON a.challenge_id = c.id "
                "WHERE a.archived_at IS NULL "
                "ORDER BY c.created_at DESC, c.id DESC, a.created_at ASC, a.id ASC"
            )
            params = {}

        rows = (await session.execute(sql_stmt, params)).all()

        by_ch: dict[UUID, ChallengeView] = {}
        for r in rows:
            cid = UUID(str(r.cid))
            if cid not in by_ch:
                by_ch[cid] = ChallengeView(
                    challenge_id=cid,
                    circle_id=UUID(str(r.circle_id)),
                    creator_id=UUID(str(r.creator_id)),
                    conditions=str(r.conditions),
                    stakes=str(r.stakes_text) if r.stakes_text is not None else None,
                    deadline=r.deadline,
                    mode=cast(ChallengeMode, str(r.mode)),
                    attempts=[],
                )
            is_part = UUID(str(r.participant_id)) == actor.subject
            by_ch[cid].attempts.append(
                AttemptView(
                    attempt_id=UUID(str(r.aid)),
                    challenge_id=cid,
                    circle_id=UUID(str(r.circle_id)),
                    participant_id=UUID(str(r.participant_id)),
                    reviewer_id=UUID(str(r.reviewer_id)),
                    mode=cast(ChallengeMode, str(r.mode)),
                    required_unit=r.locked_unit,
                    target_amount=r.locked_target_amount,
                    state=cast(AttemptState, str(r.state)),
                    version=int(r.version),
                    conditions=str(r.conditions),
                    stakes=str(r.stakes_text) if r.stakes_text is not None else None,
                    deadline=r.deadline,
                    decided_at=r.decided_at,
                    bound_goal_id=UUID(str(r.bound_goal_id))
                    if is_part and r.bound_goal_id is not None
                    else None,
                )
            )
        return ChallengeListResponse(challenges=list(by_ch.values()))
