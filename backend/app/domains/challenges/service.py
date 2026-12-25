"""Challenges and single-table participation transitions (S44)."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db.runtime import Database
from app.core.outbox.events import Event, enqueue
from app.core.security.context import Actor, scoped
from app.domains.challenges.wire import (
    AttemptDecisionRequest,
    AttemptState,
    AttemptView,
    ChallengeCreateRequest,
    ChallengeListResponse,
    ChallengeMode,
    ChallengeView,
)
from app.domains.notifications.registry import (
    InboxDeliveryTarget,
    register_audience_resolver,
)

MIN_DEADLINE_AHEAD = timedelta(minutes=5)
MAX_DEADLINE_AHEAD = timedelta(days=30)

TERMINAL_STATES: frozenset[str] = frozenset(
    {"declined", "passed", "unreviewed_pass", "failed", "expired", "voided"}
)


@dataclass(frozen=True, slots=True)
class TransitionSpec:
    allowed_sources: frozenset[str]
    actor_role: str  # "participant" | "reviewer" | "system"
    requires_before_deadline: bool
    destination: AttemptState


# Single transition table for challenge attempt lifecycle.
TRANSITIONS: dict[str, TransitionSpec] = {
    "accept": TransitionSpec(
        allowed_sources=frozenset({"invited"}),
        actor_role="participant",
        requires_before_deadline=True,
        destination="accepted",
    ),
    "decline": TransitionSpec(
        allowed_sources=frozenset({"invited"}),
        actor_role="participant",
        requires_before_deadline=True,
        destination="declined",
    ),
    "expire": TransitionSpec(
        allowed_sources=frozenset({"invited", "accepted"}),
        actor_role="system",
        requires_before_deadline=False,
        destination="expired",
    ),
    "void": TransitionSpec(
        allowed_sources=frozenset({"invited", "accepted", "submitted", "waiting_review"}),
        actor_role="system",
        requires_before_deadline=False,
        destination="voided",
    ),
}


def _as_mode(val: str) -> ChallengeMode:
    return "log_rule" if val == "log_rule" else "manual_proof"


def _as_state(val: str) -> AttemptState:
    valid: tuple[AttemptState, ...] = (
        "invited",
        "accepted",
        "declined",
        "submitted",
        "waiting_review",
        "passed",
        "unreviewed_pass",
        "failed",
        "expired",
        "voided",
    )
    for item in valid:
        if item == val:
            return item
    return "voided"


async def create_challenge(
    db: Database,
    *,
    actor: Actor,
    circle_id: UUID,
    payload: ChallengeCreateRequest,
    now: datetime | None = None,
) -> ChallengeView:
    from app.jobs.registry import EVENTS

    ts = now or datetime.now(UTC)
    if payload.deadline < ts + MIN_DEADLINE_AHEAD or payload.deadline > ts + MAX_DEADLINE_AHEAD:
        raise HTTPException(status_code=422, detail="deadline_out_of_bounds")
    if payload.mode == "log_rule" and payload.log_rule is None:
        raise HTTPException(status_code=422, detail="log_rule_required")
    if payload.mode == "manual_proof" and payload.log_rule is not None:
        raise HTTPException(status_code=422, detail="log_rule_forbidden_for_manual_proof")

    unique_participants = list(dict.fromkeys(payload.participant_ids))
    if actor.subject in unique_participants:
        raise HTTPException(status_code=403, detail="self_review_forbidden")

    challenge_id = uuid4()
    log_rule_json = (
        json.dumps(payload.log_rule.model_dump(mode="json"))
        if payload.log_rule is not None
        else None
    )

    async with scoped(db, actor, "challenges.create", circle_id) as session:
        creator_ok = (
            await session.execute(
                text("SELECT challenges.is_circle_member(:cid, :pid)"),
                {"cid": circle_id, "pid": actor.subject},
            )
        ).scalar_one()
        if not bool(creator_ok):
            raise HTTPException(status_code=403, detail="not_circle_member")

        for pid in unique_participants:
            member_ok = (
                await session.execute(
                    text("SELECT challenges.is_circle_member(:cid, :pid)"),
                    {"cid": circle_id, "pid": pid},
                )
            ).scalar_one()
            if not bool(member_ok):
                raise HTTPException(status_code=409, detail="participant_not_circle_member")
            blocked = (
                await session.execute(
                    text("SELECT challenges.is_blocked_pair(:a, :b)"),
                    {"a": actor.subject, "b": pid},
                )
            ).scalar_one()
            if bool(blocked):
                raise HTTPException(status_code=403, detail="blocked_participant")

        await session.execute(
            text(
                "INSERT INTO challenges.challenges "
                "(id, circle_id, creator_id, conditions, stakes_text, deadline, mode, log_rule) "
                "VALUES (:id, :cid, :creator, :cond, :stakes, :dl, :mode, CAST(:rule AS jsonb))"
            ),
            {
                "id": challenge_id,
                "cid": circle_id,
                "creator": actor.subject,
                "cond": payload.conditions,
                "stakes": payload.stakes,
                "dl": payload.deadline,
                "mode": payload.mode,
                "rule": log_rule_json,
            },
        )

        attempts: list[AttemptView] = []
        for pid in unique_participants:
            aid = uuid4()
            await session.execute(
                text(
                    "INSERT INTO challenges.challenge_attempts "
                    "(id, challenge_id, circle_id, participant_id, reviewer_id, mode, state, "
                    "version, locked_unit, locked_target_amount, deadline) "
                    "VALUES (:id, :chid, :cid, :pid, :rev, :mode, 'invited', 1, "
                    ":unit, :amt, :dl)"
                ),
                {
                    "id": aid,
                    "chid": challenge_id,
                    "cid": circle_id,
                    "pid": pid,
                    "rev": actor.subject,
                    "mode": payload.mode,
                    "unit": payload.log_rule.required_unit if payload.log_rule else None,
                    "amt": payload.log_rule.target_amount if payload.log_rule else None,
                    "dl": payload.deadline,
                },
            )
            await session.execute(
                text(
                    "INSERT INTO challenges.attempt_history "
                    "(id, attempt_id, version, from_state, to_state, event_name, actor_id) "
                    "VALUES (:id, :aid, 1, 'none', 'invited', 'invite', :actor)"
                ),
                {"id": uuid4(), "aid": aid, "actor": actor.subject},
            )
            attempts.append(
                AttemptView(
                    attempt_id=aid,
                    challenge_id=challenge_id,
                    circle_id=circle_id,
                    participant_id=pid,
                    reviewer_id=actor.subject,
                    mode=payload.mode,
                    required_unit=payload.log_rule.required_unit if payload.log_rule else None,
                    target_amount=payload.log_rule.target_amount if payload.log_rule else None,
                    state="invited",
                    version=1,
                    conditions=payload.conditions,
                    stakes=payload.stakes,
                    deadline=payload.deadline,
                    decided_at=None,
                    bound_goal_id=None,
                )
            )

        ev = Event(
            event_id=uuid4(),
            stream=circle_id,
            seq=int(ts.timestamp() * 1_000_000),
            version=1,
            kind="challenges.invited",
            resource_id=challenge_id,
            occurred_at=ts,
        )
        await enqueue(session, ev, EVENTS["challenges.invited"])

    return ChallengeView(
        challenge_id=challenge_id,
        circle_id=circle_id,
        creator_id=actor.subject,
        conditions=payload.conditions,
        stakes=payload.stakes,
        deadline=payload.deadline,
        mode=payload.mode,
        attempts=attempts,
    )


async def decide_attempt(
    db: Database,
    *,
    actor: Actor,
    attempt_id: UUID,
    payload: AttemptDecisionRequest,
    now: datetime | None = None,
) -> AttemptView:
    spec = TRANSITIONS.get(payload.choice)
    if spec is None:
        raise HTTPException(status_code=422, detail="unknown_transition")

    ts = now or datetime.now(UTC)
    async with scoped(db, actor, "challenges.decide", attempt_id) as session:
        row = (
            await session.execute(
                text(
                    "SELECT a.id, a.challenge_id, a.circle_id, a.participant_id, a.reviewer_id, "
                    "a.mode, a.state, a.version, a.locked_unit, a.locked_target_amount, "
                    "a.deadline, c.conditions, c.stakes_text "
                    "FROM challenges.challenge_attempts a "
                    "JOIN challenges.challenges c ON c.id = a.challenge_id "
                    "WHERE a.id = :aid FOR UPDATE OF a"
                ),
                {"aid": attempt_id},
            )
        ).first()
        if row is None:
            raise HTTPException(status_code=404, detail="attempt_not_found")
        if UUID(str(row.participant_id)) != actor.subject:
            raise HTTPException(status_code=403, detail="not_attempt_participant")

        cur_state = str(row.state)
        if cur_state in TERMINAL_STATES or cur_state not in spec.allowed_sources:
            raise HTTPException(status_code=409, detail="invalid_attempt_transition")
        if spec.requires_before_deadline and ts >= row.deadline:
            raise HTTPException(status_code=409, detail="challenge_deadline_passed")

        circle_id = UUID(str(row.circle_id))
        member_ok = (
            await session.execute(
                text("SELECT challenges.is_circle_member(:cid, :pid)"),
                {"cid": circle_id, "pid": actor.subject},
            )
        ).scalar_one()
        if not bool(member_ok):
            raise HTTPException(status_code=403, detail="not_circle_member")

        bound_goal_id: UUID | None = None
        if payload.choice == "accept" and str(row.mode) == "log_rule":
            if payload.goal_id is None:
                raise HTTPException(status_code=422, detail="goal_id_required_for_log_rule")
            goal_ok = (
                await session.execute(
                    text("SELECT challenges.verify_owned_goal(:gid, :owner, :unit)"),
                    {
                        "gid": payload.goal_id,
                        "owner": actor.subject,
                        "unit": str(row.locked_unit),
                    },
                )
            ).scalar_one()
            if not bool(goal_ok):
                raise HTTPException(status_code=404, detail="owned_goal_not_found_or_unit_mismatch")
            bound_goal_id = payload.goal_id
        elif payload.goal_id is not None:
            raise HTTPException(status_code=422, detail="goal_id_only_for_accept_log_rule")

        new_version = int(row.version) + 1
        await session.execute(
            text(
                "UPDATE challenges.challenge_attempts "
                "SET state = :next_state, version = :ver, bound_goal_id = :gid, decided_at = :ts "
                "WHERE id = :aid"
            ),
            {
                "next_state": spec.destination,
                "ver": new_version,
                "gid": bound_goal_id,
                "ts": ts,
                "aid": attempt_id,
            },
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
                "from_s": cur_state,
                "to_s": spec.destination,
                "ev": payload.choice,
                "actor": actor.subject,
            },
        )

        return AttemptView(
            attempt_id=attempt_id,
            challenge_id=UUID(str(row.challenge_id)),
            circle_id=circle_id,
            participant_id=actor.subject,
            reviewer_id=UUID(str(row.reviewer_id)),
            mode=_as_mode(str(row.mode)),
            required_unit=row.locked_unit,
            target_amount=row.locked_target_amount,
            state=spec.destination,
            version=new_version,
            conditions=str(row.conditions),
            stakes=str(row.stakes_text) if row.stakes_text is not None else None,
            deadline=row.deadline,
            decided_at=ts,
            bound_goal_id=bound_goal_id,
        )


async def get_attempt(
    db: Database,
    *,
    actor: Actor,
    attempt_id: UUID,
) -> AttemptView:
    async with scoped(db, actor, "challenges.attempt.read", attempt_id) as session:
        row = (
            await session.execute(
                text(
                    "SELECT a.id, a.challenge_id, a.circle_id, a.participant_id, a.reviewer_id, "
                    "a.mode, a.state, a.version, a.bound_goal_id, a.deadline, a.decided_at, "
                    "a.locked_unit, a.locked_target_amount, "
                    "c.conditions, c.stakes_text "
                    "FROM challenges.challenge_attempts a "
                    "JOIN challenges.challenges c ON c.id = a.challenge_id "
                    "WHERE a.id = :aid"
                ),
                {"aid": attempt_id},
            )
        ).first()
        if row is None:
            raise HTTPException(status_code=404, detail="attempt_not_found")
        is_participant = UUID(str(row.participant_id)) == actor.subject
        return AttemptView(
            attempt_id=UUID(str(row.id)),
            challenge_id=UUID(str(row.challenge_id)),
            circle_id=UUID(str(row.circle_id)),
            participant_id=UUID(str(row.participant_id)),
            reviewer_id=UUID(str(row.reviewer_id)),
            mode=_as_mode(str(row.mode)),
            required_unit=row.locked_unit,
            target_amount=row.locked_target_amount,
            state=_as_state(str(row.state)),
            version=int(row.version),
            conditions=str(row.conditions),
            stakes=str(row.stakes_text) if row.stakes_text is not None else None,
            deadline=row.deadline,
            decided_at=row.decided_at,
            # Never disclose participant's private goal_id to reviewer!
            bound_goal_id=UUID(str(row.bound_goal_id))
            if is_participant and row.bound_goal_id is not None
            else None,
        )


async def list_my_challenges(db: Database, *, actor: Actor) -> ChallengeListResponse:
    async with scoped(db, actor, "challenges.list", actor.subject) as session:
        rows = (
            await session.execute(
                text(
                    "SELECT a.id AS attempt_id, a.challenge_id, a.circle_id, "
                    "a.participant_id, a.reviewer_id, a.mode, a.state, a.version, "
                    "a.bound_goal_id, a.deadline, a.decided_at, "
                    "a.locked_unit, a.locked_target_amount, "
                    "c.creator_id, c.conditions, c.stakes_text "
                    "FROM challenges.challenge_attempts a "
                    "JOIN challenges.challenges c ON c.id = a.challenge_id "
                    "ORDER BY c.deadline ASC LIMIT 100"
                )
            )
        ).all()
        by_challenge: dict[UUID, ChallengeView] = {}
        for r in rows:
            chid = UUID(str(r.challenge_id))
            if chid not in by_challenge:
                by_challenge[chid] = ChallengeView(
                    challenge_id=chid,
                    circle_id=UUID(str(r.circle_id)),
                    creator_id=UUID(str(r.creator_id)),
                    conditions=str(r.conditions),
                    stakes=str(r.stakes_text) if r.stakes_text is not None else None,
                    deadline=r.deadline,
                    mode=_as_mode(str(r.mode)),
                    attempts=[],
                )
            is_participant = UUID(str(r.participant_id)) == actor.subject
            by_challenge[chid].attempts.append(
                AttemptView(
                    attempt_id=UUID(str(r.attempt_id)),
                    challenge_id=chid,
                    circle_id=UUID(str(r.circle_id)),
                    participant_id=UUID(str(r.participant_id)),
                    reviewer_id=UUID(str(r.reviewer_id)),
                    mode=_as_mode(str(r.mode)),
                    required_unit=r.locked_unit,
                    target_amount=r.locked_target_amount,
                    state=_as_state(str(r.state)),
                    version=int(r.version),
                    conditions=str(r.conditions),
                    stakes=str(r.stakes_text) if r.stakes_text is not None else None,
                    deadline=r.deadline,
                    decided_at=r.decided_at,
                    bound_goal_id=UUID(str(r.bound_goal_id))
                    if is_participant and r.bound_goal_id is not None
                    else None,
                )
            )
        return ChallengeListResponse(challenges=list(by_challenge.values()))


async def _challenge_invited_audience(
    session: AsyncSession,
    event: Event,
) -> list[InboxDeliveryTarget]:
    rows = (
        await session.execute(
            text(
                "SELECT id, participant_id, reviewer_id FROM challenges.challenge_attempts "
                "WHERE challenge_id = :chid AND state = 'invited'"
            ),
            {"chid": event.resource_id},
        )
    ).all()
    return [
        InboxDeliveryTarget(
            principal_id=UUID(str(r.participant_id)),
            category="challenges",
            target_kind="challenge_attempt",
            target_id=UUID(str(r.id)),
            actor_id=UUID(str(r.reviewer_id)),
            summary="You were invited to a circle challenge.",
        )
        for r in rows
    ]


def register_challenge_notifications() -> None:
    register_audience_resolver("challenges.invited", _challenge_invited_audience)
