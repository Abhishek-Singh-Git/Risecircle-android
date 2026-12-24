"""S48 service: attach validated proof atomically and start 12-hour review clock."""

from __future__ import annotations

from datetime import datetime, timedelta
from uuid import UUID, uuid4

from fastapi import HTTPException
from sqlalchemy import text

from app.core.db.runtime import Database
from app.core.outbox.events import Event, enqueue
from app.core.security.context import Actor, scoped
from app.domains.challenges.submissions.wire import SubmitProofResponse


async def submit_proof(
    db: Database,
    *,
    actor: Actor,
    attempt_id: UUID,
    asset_id: UUID,
) -> SubmitProofResponse:
    async with scoped(db, actor, "challenges.attempt.submit", attempt_id) as session:
        # 1. Lock attempt first
        att = (
            await session.execute(
                text(
                    "SELECT id, challenge_id, circle_id, participant_id, reviewer_id, "
                    "mode, state, version, deadline "
                    "FROM challenges.challenge_attempts WHERE id = :aid FOR UPDATE"
                ),
                {"aid": attempt_id},
            )
        ).first()
        if att is None:
            raise HTTPException(status_code=404, detail="attempt_not_found")
        if UUID(str(att.participant_id)) != actor.subject:
            raise HTTPException(status_code=403, detail="not_attempt_participant")
        if str(att.mode) != "manual_proof":
            raise HTTPException(status_code=422, detail="attempt_not_manual_proof")
        if str(att.state) != "accepted":
            raise HTTPException(status_code=409, detail="attempt_not_accepted")
        db_now: datetime = (await session.execute(text("SELECT clock_timestamp()"))).scalar_one()
        if db_now >= att.deadline:
            raise HTTPException(status_code=409, detail="submission_deadline_passed")

        circle_id = UUID(str(att.circle_id))
        reviewer_id = UUID(str(att.reviewer_id))

        # 2. Consume matching ready asset atomically (locks media_assets row)
        consumed = (
            await session.execute(
                text("SELECT media.consume_ready_asset(:asset, :owner, :aid, :now)"),
                {"asset": asset_id, "owner": actor.subject, "aid": attempt_id, "now": db_now},
            )
        ).scalar_one()
        if not consumed:
            raise HTTPException(status_code=409, detail="asset_unavailable_or_mismatch")

        # The consume operation may have waited for a row lock. Verify the parent
        # intent and both deadlines after acquiring it. A denial rolls back the consume.
        eligible = (
            await session.execute(
                text(
                    "SELECT a.expires_at "
                    "FROM media.media_assets a JOIN media.media_intents i ON i.id = a.intent_id "
                    "AND i.owner_id = a.owner_id AND i.attempt_id = a.attempt_id "
                    "WHERE a.id = :asset AND a.owner_id = :owner AND a.attempt_id = :aid "
                    "AND i.state = 'ready' FOR UPDATE OF i"
                ),
                {"asset": asset_id, "owner": actor.subject, "aid": attempt_id},
            )
        ).first()
        if eligible is None:
            raise HTTPException(status_code=409, detail="asset_unavailable_or_mismatch")
        # A block or membership change can commit while the asset lock is pending.
        parties_eligible = (
            await session.execute(
                text(
                    "SELECT challenges.is_circle_member(:cid, :act) "
                    "AND challenges.is_circle_member(:cid, :rev) "
                    "AND NOT challenges.is_blocked_pair(:act, :rev)"
                ),
                {"cid": circle_id, "rev": reviewer_id, "act": actor.subject},
            )
        ).scalar_one()
        if not parties_eligible:
            raise HTTPException(status_code=409, detail="reviewer_unavailable")

        db_now = (await session.execute(text("SELECT clock_timestamp()"))).scalar_one()
        if db_now >= min(eligible.expires_at, att.deadline):
            raise HTTPException(status_code=409, detail="asset_expired_or_deadline_passed")

        # 3. Transition attempt to waiting_review and insert submission with +12h clock
        new_version = int(att.version) + 1
        review_due_at = db_now + timedelta(hours=12)
        submission_id = uuid4()

        await session.execute(
            text(
                "UPDATE challenges.challenge_attempts "
                "SET state = 'waiting_review', version = :ver "
                "WHERE id = :aid"
            ),
            {"aid": attempt_id, "ver": new_version},
        )
        await session.execute(
            text(
                "INSERT INTO challenges.attempt_history "
                "(id, attempt_id, version, from_state, to_state, event_name, actor_id) "
                "VALUES (:id, :aid, :ver, 'accepted', 'waiting_review', 'submit', :actor)"
            ),
            {"id": uuid4(), "aid": attempt_id, "ver": new_version, "actor": actor.subject},
        )
        await session.execute(
            text(
                "INSERT INTO challenges.submissions "
                "(id, attempt_id, asset_id, participant_id, reviewer_id, "
                "submitted_at, review_due_at) "
                "VALUES (:id, :aid, :asset, :part, :rev, :sub, :due)"
            ),
            {
                "id": submission_id,
                "aid": attempt_id,
                "asset": asset_id,
                "part": actor.subject,
                "rev": reviewer_id,
                "sub": db_now,
                "due": review_due_at,
            },
        )
        await enqueue(
            session,
            Event(
                event_id=uuid4(),
                stream=attempt_id,
                seq=new_version,
                version=1,
                kind="challenges.review.due",
                resource_id=submission_id,
                occurred_at=review_due_at,
            ),
            ("challenges.review.due",),
        )

    return SubmitProofResponse(
        submission_id=submission_id,
        attempt_id=attempt_id,
        state="waiting_review",
        version=new_version,
        submitted_at=db_now,
        review_due_at=review_due_at,
    )
