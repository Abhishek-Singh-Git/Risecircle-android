"""Bounded FIFO timeout queue with full revalidation on promotion (S40)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.authorization.consent import evaluate_grant
from app.domains.support.service import (
    _consume_daily_counter,
    _lock_parties_in_order,
    _principal_local_day,
)
from app.domains.timeouts.service import (
    MAX_TIMEOUTS_RECEIVED_CEILING,
    create_timeout_lease,
    is_forbidden_target,
)
from app.domains.timeouts.wire import TimeoutCreateIn, TimeoutLeaseOut

QUEUE_TTL = timedelta(minutes=5)


async def enqueue_or_activate_timeout(
    session: AsyncSession,
    *,
    helper_id: UUID,
    contract_id: UUID,
    payload: TimeoutCreateIn,
    now: datetime | None = None,
) -> TimeoutLeaseOut:
    """Activate immediately if slot is free; otherwise enqueue 1 waiting item (<=5m TTL)."""
    ts = now or datetime.now(UTC)
    if is_forbidden_target(payload.app_ref):
        raise HTTPException(status_code=403, detail="forbidden_restriction_target")
    if not payload.device_capable:
        raise HTTPException(status_code=409, detail="device_incapable")

    req_key = payload.activation_id or uuid4()

    # Idempotent replay on existing request_key in queue
    existing_q = (
        await session.execute(
            text(
                "SELECT id, contract_id, episode_id, app_package, duration_seconds, "
                "status, created_at, expires_at, helper_id "
                "FROM timeouts.timeout_queue WHERE request_key = :rk"
            ),
            {"rk": req_key},
        )
    ).first()
    if existing_q is not None:
        if UUID(str(existing_q.helper_id)) != helper_id:
            raise HTTPException(status_code=409, detail="request_key_conflict")
        return TimeoutLeaseOut(
            lease_id=UUID(str(existing_q.id)),
            activation_id=req_key,
            contract_id=UUID(str(existing_q.contract_id)),
            episode_id=UUID(str(existing_q.episode_id)),
            app_ref=str(existing_q.app_package),
            duration_seconds=int(existing_q.duration_seconds),
            status=str(existing_q.status),
            started_at=existing_q.created_at,
            expires_at=existing_q.expires_at,
            remaining_daily_timeouts=0,
            queued=True,
            position=1 if str(existing_q.status) == "waiting" else None,
        )

    info = (
        await session.execute(
            text(
                "SELECT circle_id, doer_id, helper_id, current_version, state, expires_at "
                "FROM support.contract_info(:cid)"
            ),
            {"cid": contract_id},
        )
    ).first()
    if info is None:
        raise HTTPException(status_code=404, detail="contract_not_found")
    if UUID(str(info.helper_id)) != helper_id:
        raise HTTPException(status_code=403, detail="not_contract_helper")
    doer_id = UUID(str(info.doer_id))
    if doer_id == helper_id:
        raise HTTPException(status_code=403, detail="self_timeout_forbidden")
    if str(info.state) != "active" or info.expires_at <= ts:
        raise HTTPException(status_code=409, detail="contract_not_active")
    if int(info.current_version) != payload.version:
        raise HTTPException(status_code=409, detail="contract_version_conflict")

    circle_id = UUID(str(info.circle_id))
    granted = await evaluate_grant(
        session,
        circle_id=circle_id,
        doer_id=doer_id,
        helper_id=helper_id,
        scope="timeout",
        app_package=payload.app_ref,
    )
    if not granted:
        raise HTTPException(status_code=403, detail="timeout_scope_not_granted")

    eligible = (
        await session.execute(
            text("SELECT timeouts.episode_eligible(:eid, :did, :app)"),
            {"eid": payload.episode_id, "did": doer_id, "app": payload.app_ref},
        )
    ).scalar_one()
    if not bool(eligible):
        raise HTTPException(status_code=409, detail="episode_not_eligible")

    await session.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:k, 0))"),
        {"k": f"timeout:{doer_id}:{payload.app_ref}"},
    )
    await session.execute(
        text("SELECT timeouts.expire_stale_for_app(:did, :app, :ts)"),
        {"did": doer_id, "app": payload.app_ref, "ts": ts},
    )
    await session.execute(
        text(
            "UPDATE timeouts.timeout_queue "
            "SET status = 'expired', cancel_reason = 'ttl_expired' "
            "WHERE doer_id = :did AND app_package = :app "
            "AND status = 'waiting' AND expires_at <= :ts"
        ),
        {"did": doer_id, "app": payload.app_ref, "ts": ts},
    )

    active = (
        await session.execute(
            text(
                "SELECT id FROM timeouts.timeout_leases "
                "WHERE doer_id = :did AND app_package = :app AND status = 'active'"
            ),
            {"did": doer_id, "app": payload.app_ref},
        )
    ).first()
    if active is None:
        return await create_timeout_lease(
            session,
            helper_id=helper_id,
            contract_id=contract_id,
            payload=TimeoutCreateIn(
                app_ref=payload.app_ref,
                duration_seconds=payload.duration_seconds,
                episode_id=payload.episode_id,
                version=payload.version,
                activation_id=req_key,
                device_capable=payload.device_capable,
            ),
            now=ts,
        )

    waiting = (
        await session.execute(
            text(
                "SELECT id FROM timeouts.timeout_queue "
                "WHERE doer_id = :did AND app_package = :app AND status = 'waiting'"
            ),
            {"did": doer_id, "app": payload.app_ref},
        )
    ).first()
    if waiting is not None:
        raise HTTPException(status_code=409, detail="timeout_queue_full")

    q_id = uuid4()
    q_exp = min(ts + QUEUE_TTL, info.expires_at)
    await session.execute(
        text(
            "INSERT INTO timeouts.timeout_queue "
            "(id, request_key, circle_id, contract_id, episode_id, doer_id, helper_id, "
            "app_package, contract_version, duration_seconds, status, created_at, expires_at) "
            "VALUES (:id, :rk, :cid, :kid, :eid, :did, :hid, :app, :ver, :dur, "
            "'waiting', :ts, :exp)"
        ),
        {
            "id": q_id,
            "rk": req_key,
            "cid": circle_id,
            "kid": contract_id,
            "eid": payload.episode_id,
            "did": doer_id,
            "hid": helper_id,
            "app": payload.app_ref,
            "ver": payload.version,
            "dur": payload.duration_seconds,
            "ts": ts,
            "exp": q_exp,
        },
    )

    return TimeoutLeaseOut(
        lease_id=q_id,
        activation_id=req_key,
        contract_id=contract_id,
        episode_id=payload.episode_id,
        app_ref=payload.app_ref,
        duration_seconds=payload.duration_seconds,
        status="waiting",
        started_at=ts,
        expires_at=q_exp,
        remaining_daily_timeouts=0,
        queued=True,
        position=1,
    )


async def promote_next_timeout(
    session: AsyncSession,
    *,
    doer_id: UUID,
    app_package: str,
    now: datetime | None = None,
) -> TimeoutLeaseOut | None:
    """Lock (doer, app), revalidate consent/episode/cap/lease, and promote FIFO waiting item."""
    ts = now or datetime.now(UTC)
    await session.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:k, 0))"),
        {"k": f"timeout:{doer_id}:{app_package}"},
    )
    await session.execute(
        text("SELECT timeouts.expire_stale_for_app(:did, :app, :ts)"),
        {"did": doer_id, "app": app_package, "ts": ts},
    )
    await session.execute(
        text(
            "UPDATE timeouts.timeout_queue "
            "SET status = 'expired', cancel_reason = 'ttl_expired' "
            "WHERE doer_id = :did AND app_package = :app "
            "AND status = 'waiting' AND expires_at <= :ts"
        ),
        {"did": doer_id, "app": app_package, "ts": ts},
    )

    active = (
        await session.execute(
            text(
                "SELECT id FROM timeouts.timeout_leases "
                "WHERE doer_id = :did AND app_package = :app AND status = 'active'"
            ),
            {"did": doer_id, "app": app_package},
        )
    ).first()
    if active is not None:
        return None

    q = (
        await session.execute(
            text(
                "SELECT id, request_key, circle_id, contract_id, episode_id, helper_id, "
                "contract_version, duration_seconds "
                "FROM timeouts.timeout_queue "
                "WHERE doer_id = :did AND app_package = :app AND status = 'waiting' "
                "ORDER BY created_at ASC, id ASC LIMIT 1 FOR UPDATE SKIP LOCKED"
            ),
            {"did": doer_id, "app": app_package},
        )
    ).first()
    if q is None:
        return None

    q_id = UUID(str(q.id))
    contract_id = UUID(str(q.contract_id))
    helper_id = UUID(str(q.helper_id))
    circle_id = UUID(str(q.circle_id))
    episode_id = UUID(str(q.episode_id))

    info = (
        await session.execute(
            text("SELECT current_version, state, expires_at FROM support.contract_info(:cid)"),
            {"cid": contract_id},
        )
    ).first()
    if (
        info is None
        or str(info.state) != "active"
        or info.expires_at <= ts
        or int(info.current_version) != int(q.contract_version)
    ):
        await session.execute(
            text(
                "UPDATE timeouts.timeout_queue "
                "SET status = 'denied', cancel_reason = 'contract_revoked_or_stale' "
                "WHERE id = :qid"
            ),
            {"qid": q_id},
        )
        return None

    granted = await evaluate_grant(
        session,
        circle_id=circle_id,
        doer_id=doer_id,
        helper_id=helper_id,
        scope="timeout",
        app_package=app_package,
    )
    eligible = (
        await session.execute(
            text("SELECT timeouts.episode_eligible(:eid, :did, :app)"),
            {"eid": episode_id, "did": doer_id, "app": app_package},
        )
    ).scalar_one()
    if not granted or not bool(eligible):
        await session.execute(
            text(
                "UPDATE timeouts.timeout_queue "
                "SET status = 'denied', cancel_reason = 'grant_or_episode_ineligible' "
                "WHERE id = :qid"
            ),
            {"qid": q_id},
        )
        return None

    await _lock_parties_in_order(session, [helper_id, doer_id])
    target_day, target_zone, target_retry = await _principal_local_day(session, doer_id, ts)
    try:
        rem_timeouts = await _consume_daily_counter(
            session,
            party_id=doer_id,
            kind="timeout_received",
            local_date=target_day,
            scope="global",
            cap=MAX_TIMEOUTS_RECEIVED_CEILING,
            retry_after_secs=target_retry,
        )
    except HTTPException:
        await session.execute(
            text(
                "UPDATE timeouts.timeout_queue "
                "SET status = 'denied', cancel_reason = 'daily_cap_exhausted' "
                "WHERE id = :qid"
            ),
            {"qid": q_id},
        )
        return None

    local_now = ts.astimezone(ZoneInfo(target_zone))
    next_midnight = (local_now + timedelta(days=1)).replace(
        hour=0, minute=0, second=0, microsecond=0
    )
    dur = int(q.duration_seconds)
    expires_at = min(ts + timedelta(seconds=dur), next_midnight.astimezone(UTC), info.expires_at)
    lease_id = uuid4()
    req_key = UUID(str(q.request_key))

    prev_actor = (
        await session.execute(text("SELECT COALESCE(current_setting('rise.actor', true), '')"))
    ).scalar_one()
    await session.execute(
        text("SELECT set_config('rise.actor', :h, true)"),
        {"h": str(helper_id)},
    )
    await session.execute(
        text(
            "INSERT INTO timeouts.timeout_leases "
            "(id, activation_id, circle_id, contract_id, episode_id, doer_id, helper_id, "
            "app_package, contract_version, duration_seconds, status, started_at, expires_at) "
            "VALUES (:id, :aid, :cid, :kid, :eid, :did, :hid, :app, :ver, :dur, "
            "'active', :ts, :exp)"
        ),
        {
            "id": lease_id,
            "aid": req_key,
            "cid": circle_id,
            "kid": contract_id,
            "eid": episode_id,
            "did": doer_id,
            "hid": helper_id,
            "app": app_package,
            "ver": int(q.contract_version),
            "dur": dur,
            "ts": ts,
            "exp": expires_at,
        },
    )
    await session.execute(
        text("SELECT set_config('rise.actor', :p, true)"),
        {"p": str(prev_actor)},
    )
    await session.execute(
        text(
            "UPDATE timeouts.timeout_queue "
            "SET status = 'promoted', promoted_lease_id = :lid WHERE id = :qid"
        ),
        {"lid": lease_id, "qid": q_id},
    )

    return TimeoutLeaseOut(
        lease_id=lease_id,
        activation_id=req_key,
        contract_id=contract_id,
        episode_id=episode_id,
        app_ref=app_package,
        duration_seconds=dur,
        status="active",
        started_at=ts,
        expires_at=expires_at,
        remaining_daily_timeouts=rem_timeouts,
        queued=False,
        position=None,
    )


async def cancel_queued_timeout(
    session: AsyncSession,
    *,
    actor_id: UUID,
    queue_id: UUID,
    reason: str = "cancelled_by_actor",
) -> None:
    row = (
        await session.execute(
            text(
                "UPDATE timeouts.timeout_queue "
                "SET status = 'cancelled', cancel_reason = :reason "
                "WHERE id = :qid AND status = 'waiting' "
                "AND (doer_id = :aid OR helper_id = :aid) "
                "RETURNING id"
            ),
            {"qid": queue_id, "aid": actor_id, "reason": reason},
        )
    ).first()
    if row is None:
        raise HTTPException(status_code=404, detail="queued_timeout_not_found")
