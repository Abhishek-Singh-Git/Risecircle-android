"""Bounded timeout lease service (S39)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.authorization.consent import evaluate_grant
from app.core.outbox.events import Event, enqueue
from app.domains.support.service import (
    _consume_daily_counter,
    _lock_parties_in_order,
    _principal_local_day,
)
from app.domains.timeouts.wire import (
    TimeoutCreateIn,
    TimeoutLeaseOut,
    TimeoutListOut,
    TimeoutOverrideOut,
)

MAX_TIMEOUTS_RECEIVED_CEILING = 2
PER_TARGET_PER_MINUTE_CAP = 5

FORBIDDEN_RESTRICTION_PACKAGES = frozenset(
    {
        "dev.risecircle.shell",
        "com.android.systemui",
        "com.android.settings",
        "com.android.phone",
        "com.android.emergency",
        "com.android.dialer",
        "com.android.server.telecom",
        "com.android.permissioncontroller",
        "com.google.android.permissioncontroller",
        "com.google.android.apps.nexuslauncher",
        "com.android.launcher",
        "com.android.launcher2",
        "com.android.launcher3",
        "com.sec.android.app.launcher",
    }
)


def is_forbidden_target(app_package: str) -> bool:
    norm = app_package.strip().lower()
    if norm in FORBIDDEN_RESTRICTION_PACKAGES:
        return True
    return any(
        kw in norm
        for kw in (".emergency", ".permission", ".accessibility", ".launcher", ".systemui")
    )


async def create_timeout_lease(
    session: AsyncSession,
    *,
    helper_id: UUID,
    contract_id: UUID,
    payload: TimeoutCreateIn,
    now: datetime | None = None,
) -> TimeoutLeaseOut:
    from app.jobs.registry import EVENTS

    ts = now or datetime.now(UTC)
    if is_forbidden_target(payload.app_ref):
        raise HTTPException(status_code=403, detail="forbidden_restriction_target")
    if not payload.device_capable:
        raise HTTPException(status_code=409, detail="device_incapable")

    activation_id = payload.activation_id or uuid4()

    existing = (
        await session.execute(
            text(
                "SELECT id, activation_id, contract_id, episode_id, app_package, "
                "duration_seconds, status, started_at, expires_at, helper_id "
                "FROM timeouts.timeout_leases WHERE activation_id = :aid"
            ),
            {"aid": activation_id},
        )
    ).first()
    if existing is not None:
        if (
            UUID(str(existing.helper_id)) != helper_id
            or UUID(str(existing.contract_id)) != contract_id
        ):
            raise HTTPException(status_code=409, detail="activation_id_conflict")
        return TimeoutLeaseOut(
            lease_id=UUID(str(existing.id)),
            activation_id=activation_id,
            contract_id=contract_id,
            episode_id=UUID(str(existing.episode_id)),
            app_ref=str(existing.app_package),
            duration_seconds=int(existing.duration_seconds),
            status=str(existing.status),
            started_at=existing.started_at,
            expires_at=existing.expires_at,
            remaining_daily_timeouts=0,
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

    recent_cnt = (
        await session.execute(
            text(
                "SELECT count(*) FROM timeouts.timeout_leases "
                "WHERE helper_id = :hid AND doer_id = :did AND started_at >= :cutoff"
            ),
            {"hid": helper_id, "did": doer_id, "cutoff": ts - timedelta(minutes=1)},
        )
    ).scalar_one()
    if int(recent_cnt) >= PER_TARGET_PER_MINUTE_CAP:
        raise HTTPException(
            status_code=429,
            detail="timeout_rate_limited",
            headers={"Retry-After": "60"},
        )

    # Lock (doer, app) and parties in deterministic order; expire stale active row first.
    await session.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:k, 0))"),
        {"k": f"timeout:{doer_id}:{payload.app_ref}"},
    )
    await _lock_parties_in_order(session, [helper_id, doer_id])

    await session.execute(
        text("SELECT timeouts.expire_stale_for_app(:did, :app, :ts)"),
        {"did": doer_id, "app": payload.app_ref, "ts": ts},
    )

    overlap = (
        await session.execute(
            text(
                "SELECT id FROM timeouts.timeout_leases "
                "WHERE doer_id = :did AND app_package = :app AND status = 'active'"
            ),
            {"did": doer_id, "app": payload.app_ref},
        )
    ).first()
    if overlap is not None:
        raise HTTPException(status_code=409, detail="active_lease_overlap")

    target_day, target_zone, target_retry = await _principal_local_day(session, doer_id, ts)
    rem_timeouts = await _consume_daily_counter(
        session,
        party_id=doer_id,
        kind="timeout_received",
        local_date=target_day,
        scope="global",
        cap=MAX_TIMEOUTS_RECEIVED_CEILING,
        retry_after_secs=target_retry,
    )

    local_now = ts.astimezone(ZoneInfo(target_zone))
    next_midnight = (local_now + timedelta(days=1)).replace(
        hour=0, minute=0, second=0, microsecond=0
    )
    raw_end = ts + timedelta(seconds=payload.duration_seconds)
    expires_at = min(raw_end, next_midnight.astimezone(UTC), info.expires_at)
    if expires_at <= ts:
        raise HTTPException(status_code=409, detail="timeout_window_expired")

    lease_id = uuid4()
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
            "aid": activation_id,
            "cid": circle_id,
            "kid": contract_id,
            "eid": payload.episode_id,
            "did": doer_id,
            "hid": helper_id,
            "app": payload.app_ref,
            "ver": payload.version,
            "dur": payload.duration_seconds,
            "ts": ts,
            "exp": expires_at,
        },
    )

    prev_scope = (
        await session.execute(text("SELECT COALESCE(current_setting('rise.scope', true), '')"))
    ).scalar_one()
    await session.execute(
        text("SELECT set_config('rise.scope', :s, true)"),
        {"s": str(lease_id)},
    )
    ev = Event(
        event_id=uuid4(),
        stream=lease_id,
        seq=1,
        version=1,
        kind="timeouts.lease.activated",
        resource_id=lease_id,
        occurred_at=ts,
    )
    await enqueue(session, ev, EVENTS["timeouts.lease.activated"], due=expires_at, due_key=lease_id)
    await session.execute(
        text("SELECT set_config('rise.scope', :s, true)"),
        {"s": str(prev_scope)},
    )

    return TimeoutLeaseOut(
        lease_id=lease_id,
        activation_id=activation_id,
        contract_id=contract_id,
        episode_id=payload.episode_id,
        app_ref=payload.app_ref,
        duration_seconds=payload.duration_seconds,
        status="active",
        started_at=ts,
        expires_at=expires_at,
        remaining_daily_timeouts=rem_timeouts,
    )


async def override_timeout_lease(
    session: AsyncSession,
    *,
    doer_id: UUID,
    lease_id: UUID,
    now: datetime | None = None,
) -> TimeoutOverrideOut:
    ts = now or datetime.now(UTC)
    row = (
        await session.execute(
            text(
                "UPDATE timeouts.timeout_leases "
                "SET status = 'overridden', ended_at = :ts "
                "WHERE id = :lid AND doer_id = :did AND status = 'active' "
                "RETURNING id, status, ended_at, app_package"
            ),
            {"lid": lease_id, "did": doer_id, "ts": ts},
        )
    ).first()
    if row is None:
        raise HTTPException(status_code=404, detail="active_timeout_not_found")
    # Cancel any waiting queue entry for (doer_id, app_package) on override.
    await session.execute(
        text(
            "UPDATE timeouts.timeout_queue "
            "SET status = 'cancelled', cancel_reason = 'overridden' "
            "WHERE doer_id = :did AND app_package = :app AND status = 'waiting'"
        ),
        {"did": doer_id, "app": str(row.app_package)},
    )
    return TimeoutOverrideOut(
        lease_id=UUID(str(row.id)),
        status=str(row.status),
        ended_at=row.ended_at,
    )


async def list_my_timeouts(
    session: AsyncSession,
    *,
    actor_id: UUID,
    now: datetime | None = None,
) -> TimeoutListOut:
    ts = now or datetime.now(UTC)
    local_day, _, _ = await _principal_local_day(session, actor_id, ts)
    rows = (
        await session.execute(
            text(
                "SELECT id, activation_id, contract_id, episode_id, app_package, "
                "duration_seconds, status, started_at, expires_at "
                "FROM timeouts.timeout_leases "
                "WHERE doer_id = :aid OR helper_id = :aid "
                "ORDER BY started_at DESC LIMIT 50"
            ),
            {"aid": actor_id},
        )
    ).all()
    cnt_row = (
        await session.execute(
            text(
                "SELECT count AS cnt, cap FROM support.daily_counters "
                "WHERE party_id = :pid AND kind = 'timeout_received' "
                "AND local_date = :d AND scope = 'global'"
            ),
            {"pid": actor_id, "d": local_day},
        )
    ).first()
    rem = (
        int(cnt_row.cap) - int(cnt_row.cnt)
        if cnt_row is not None
        else MAX_TIMEOUTS_RECEIVED_CEILING
    )
    leases = [
        TimeoutLeaseOut(
            lease_id=UUID(str(r.id)),
            activation_id=UUID(str(r.activation_id)),
            contract_id=UUID(str(r.contract_id)),
            episode_id=UUID(str(r.episode_id)),
            app_ref=str(r.app_package),
            duration_seconds=int(r.duration_seconds),
            status=str(r.status),
            started_at=r.started_at,
            expires_at=r.expires_at,
            remaining_daily_timeouts=max(0, rem),
        )
        for r in rows
    ]
    return TimeoutListOut(leases=leases, remaining_daily_timeouts=max(0, rem))
