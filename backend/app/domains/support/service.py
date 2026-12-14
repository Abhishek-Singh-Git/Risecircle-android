"""Bounded nudges, non-impersonating system reminders, and partner alerts (S37)."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.authorization.consent import evaluate_grant
from app.core.db.runtime import Database
from app.core.outbox.events import Event, enqueue
from app.core.security.context import Actor, scoped
from app.domains.notifications.registry import (
    InboxDeliveryTarget,
    is_quiet_hours,
    register_audience_resolver,
)
from app.domains.support.wire import (
    NudgeCreateRequest,
    NudgeSendResponse,
    SupportActionView,
    SupportKind,
    SupportListResponse,
)

MAX_NUDGES_SENT_PER_HELPER_DAY = 5
MAX_NUDGES_RECEIVED_CEILING = 3
PER_TARGET_PER_MINUTE_CAP = 5


async def _principal_local_day(
    session: AsyncSession, principal_id: UUID, now: datetime
) -> tuple[date, str, int]:
    tz_raw = (
        await session.execute(
            text("SELECT support.principal_zone(:pid, :now)"),
            {"pid": principal_id, "now": now},
        )
    ).scalar_one()
    tz_name = str(tz_raw) if tz_raw else "UTC"
    local_now = now.astimezone(ZoneInfo(tz_name))
    next_midnight = (local_now + timedelta(days=1)).replace(
        hour=0, minute=0, second=0, microsecond=0
    )
    secs_to_midnight = max(1, int((next_midnight - local_now).total_seconds()))
    return local_now.date(), tz_name, secs_to_midnight


async def _lock_parties_in_order(session: AsyncSession, parties: list[UUID]) -> None:
    for pid in sorted(set(parties)):
        await session.execute(
            text("SELECT pg_advisory_xact_lock(hashtextextended(:k, 0))"),
            {"k": f"support:{pid}"},
        )


async def _consume_daily_counter(
    session: AsyncSession,
    *,
    party_id: UUID,
    kind: str,
    local_date: date,
    scope: str,
    cap: int,
    retry_after_secs: int,
) -> int:
    await session.execute(
        text(
            "INSERT INTO support.daily_counters (party_id, kind, local_date, scope, count, cap) "
            "VALUES (:pid, :kind, :d, :scope, 0, :cap) "
            "ON CONFLICT (party_id, kind, local_date, scope) DO UPDATE "
            "SET cap = LEAST(support.daily_counters.cap, EXCLUDED.cap)"
        ),
        {"pid": party_id, "kind": kind, "d": local_date, "scope": scope, "cap": cap},
    )
    row = (
        await session.execute(
            text(
                "UPDATE support.daily_counters "
                "SET count = count + 1, updated_at = clock_timestamp() "
                "WHERE party_id = :pid AND kind = :kind AND local_date = :d AND scope = :scope "
                "AND count < cap "
                "RETURNING count AS cnt, cap"
            ),
            {"pid": party_id, "kind": kind, "d": local_date, "scope": scope},
        )
    ).first()
    if row is None:
        raise HTTPException(
            status_code=429,
            detail="daily_nudge_cap_exhausted",
            headers={"Retry-After": str(retry_after_secs)},
        )
    return int(row.cap) - int(row.cnt)


async def send_nudge(
    db: Database,
    *,
    actor: Actor,
    contract_id: UUID,
    payload: NudgeCreateRequest,
    now: datetime | None = None,
) -> NudgeSendResponse:
    from app.jobs.registry import EVENTS

    ts = now or datetime.now(UTC)
    effect_id = payload.effect_id or uuid4()

    async with scoped(db, actor, "support.nudge.send", contract_id) as session:
        # Idempotent replay on identical effect_id by same sender
        existing = (
            await session.execute(
                text(
                    "SELECT id, effect_id, contract_id, sender_id, created_at "
                    "FROM support.support_actions WHERE effect_id = :eid"
                ),
                {"eid": effect_id},
            )
        ).first()
        if existing is not None:
            if existing.sender_id != actor.subject or existing.contract_id != contract_id:
                raise HTTPException(status_code=409, detail="effect_id_conflict")
            return NudgeSendResponse(
                action_id=UUID(str(existing.id)),
                effect_id=effect_id,
                contract_id=contract_id,
                remaining_sender_daily=0,
                remaining_target_daily=0,
                created_at=existing.created_at,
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
        if UUID(str(info.helper_id)) != actor.subject:
            raise HTTPException(status_code=403, detail="not_contract_helper")
        if UUID(str(info.doer_id)) == actor.subject:
            raise HTTPException(status_code=403, detail="self_nudge_forbidden")
        if str(info.state) != "active" or info.expires_at <= ts:
            raise HTTPException(status_code=409, detail="contract_not_active")
        if int(info.current_version) != payload.version:
            raise HTTPException(status_code=409, detail="contract_version_conflict")

        circle_id = UUID(str(info.circle_id))
        doer_id = UUID(str(info.doer_id))

        granted = await evaluate_grant(
            session,
            circle_id=circle_id,
            doer_id=doer_id,
            helper_id=actor.subject,
            scope="nudge",
        )
        if not granted:
            raise HTTPException(status_code=403, detail="nudge_scope_not_granted")

        sender_day, _, sender_retry = await _principal_local_day(session, actor.subject, ts)
        target_day, target_zone, target_retry = await _principal_local_day(session, doer_id, ts)

        if is_quiet_hours(target_zone, ts):
            raise HTTPException(status_code=409, detail="quiet_hours_active")

        # Per-actor + target 5/min throttle
        recent_count = (
            await session.execute(
                text(
                    "SELECT count(*) FROM support.support_actions "
                    "WHERE sender_id = :sid AND target_id = :tid AND kind = 'nudge' "
                    "AND created_at >= :cutoff"
                ),
                {
                    "sid": actor.subject,
                    "tid": doer_id,
                    "cutoff": ts - timedelta(minutes=1),
                },
            )
        ).scalar_one()
        if int(recent_count) >= PER_TARGET_PER_MINUTE_CAP:
            raise HTTPException(
                status_code=429,
                detail="nudge_rate_limited",
                headers={"Retry-After": "60"},
            )

        # Lock party IDs in deterministic ascending UUID order before mutating counters.
        await _lock_parties_in_order(session, [actor.subject, doer_id])

        rem_sender = await _consume_daily_counter(
            session,
            party_id=actor.subject,
            kind="nudge_sent",
            local_date=sender_day,
            scope="global",
            cap=MAX_NUDGES_SENT_PER_HELPER_DAY,
            retry_after_secs=sender_retry,
        )
        rem_target = await _consume_daily_counter(
            session,
            party_id=doer_id,
            kind="nudge_received",
            local_date=target_day,
            scope="global",
            cap=MAX_NUDGES_RECEIVED_CEILING,
            retry_after_secs=target_retry,
        )

        await session.execute(
            text(
                "INSERT INTO support.contract_counters (contract_id, kind, local_date, count) "
                "VALUES (:cid, 'nudge', :d, 1) "
                "ON CONFLICT (contract_id, kind, local_date) DO UPDATE SET "
                "count = support.contract_counters.count + 1, updated_at = clock_timestamp()"
            ),
            {"cid": contract_id, "d": target_day},
        )

        action_id = uuid4()
        await session.execute(
            text(
                "INSERT INTO support.support_actions "
                "(id, effect_id, circle_id, contract_id, sender_id, target_id, "
                "kind, message, local_date, contract_version, status, created_at) "
                "VALUES (:id, :eid, :circle, :cid, :sid, :tid, "
                "'nudge', :msg, :d, :ver, 'sent', :ts)"
            ),
            {
                "id": action_id,
                "eid": effect_id,
                "circle": circle_id,
                "cid": contract_id,
                "sid": actor.subject,
                "tid": doer_id,
                "msg": payload.message,
                "d": target_day,
                "ver": payload.version,
                "ts": ts,
            },
        )

        ev = Event(
            event_id=uuid4(),
            stream=contract_id,
            seq=int(datetime.now(UTC).timestamp() * 1_000_000),
            version=1,
            kind="support.action.sent",
            resource_id=action_id,
            occurred_at=ts,
        )
        await enqueue(session, ev, EVENTS["support.action.sent"])

        return NudgeSendResponse(
            action_id=action_id,
            effect_id=effect_id,
            contract_id=contract_id,
            remaining_sender_daily=rem_sender,
            remaining_target_daily=rem_target,
            created_at=ts,
        )


async def send_system_reminder(
    session: AsyncSession,
    *,
    circle_id: UUID,
    contract_id: UUID | None,
    target_id: UUID,
    message: str,
    effect_id: UUID,
    now: datetime | None = None,
) -> UUID:
    """Internal non-impersonating reminder port for S38."""
    from app.jobs.registry import EVENTS

    ts = now or datetime.now(UTC)
    target_day, target_zone, _ = await _principal_local_day(session, target_id, ts)
    if is_quiet_hours(target_zone, ts):
        raise HTTPException(status_code=409, detail="quiet_hours_active")

    action_id = uuid4()
    await session.execute(
        text(
            "INSERT INTO support.support_actions "
            "(id, effect_id, circle_id, contract_id, sender_id, target_id, "
            "kind, message, local_date, status, created_at) "
            "VALUES (:id, :eid, :circle, :cid, NULL, :tid, 'reminder', :msg, :d, 'sent', :ts) "
            "ON CONFLICT (effect_id) DO NOTHING"
        ),
        {
            "id": action_id,
            "eid": effect_id,
            "circle": circle_id,
            "cid": contract_id,
            "tid": target_id,
            "msg": message[:160],
            "d": target_day,
            "ts": ts,
        },
    )
    ev = Event(
        event_id=uuid4(),
        stream=circle_id,
        seq=int(datetime.now(UTC).timestamp() * 1_000_000),
        version=1,
        kind="support.action.sent",
        resource_id=action_id,
        occurred_at=ts,
    )
    await enqueue(session, ev, EVENTS["support.action.sent"])
    return action_id


async def send_partner_alert(
    session: AsyncSession,
    *,
    circle_id: UUID,
    contract_id: UUID,
    target_id: UUID,
    helper_id: UUID,
    message: str,
    effect_id: UUID,
    now: datetime | None = None,
) -> UUID:
    """Internal partner alert port for S38; requires active grant and partner assignment."""
    from app.jobs.registry import EVENTS

    ts = now or datetime.now(UTC)
    target_day, target_zone, _ = await _principal_local_day(session, target_id, ts)
    if is_quiet_hours(target_zone, ts):
        raise HTTPException(status_code=409, detail="quiet_hours_active")

    granted = await evaluate_grant(
        session,
        circle_id=circle_id,
        doer_id=target_id,
        helper_id=helper_id,
        scope="partner_alert",
    )
    if not granted:
        raise HTTPException(status_code=403, detail="partner_alert_not_granted")

    assigned = (
        await session.execute(
            text("SELECT support.is_assigned_partner(:c, :d, :h, :dt)"),
            {"c": circle_id, "d": target_id, "h": helper_id, "dt": target_day},
        )
    ).scalar_one()
    if not bool(assigned):
        raise HTTPException(status_code=409, detail="partner_not_assigned")

    action_id = uuid4()
    await session.execute(
        text(
            "INSERT INTO support.support_actions "
            "(id, effect_id, circle_id, contract_id, sender_id, target_id, "
            "kind, message, local_date, status, created_at) "
            "VALUES (:id, :eid, :circle, :cid, NULL, :tid, 'partner_alert', :msg, :d, 'sent', :ts) "
            "ON CONFLICT (effect_id) DO NOTHING"
        ),
        {
            "id": action_id,
            "eid": effect_id,
            "circle": circle_id,
            "cid": contract_id,
            "tid": target_id,
            "msg": message[:160],
            "d": target_day,
            "ts": ts,
        },
    )
    ev = Event(
        event_id=uuid4(),
        stream=circle_id,
        seq=int(datetime.now(UTC).timestamp() * 1_000_000),
        version=1,
        kind="support.action.sent",
        resource_id=action_id,
        occurred_at=ts,
    )
    await enqueue(session, ev, EVENTS["support.action.sent"])
    return action_id


async def list_my_support(
    db: Database,
    *,
    actor: Actor,
    now: datetime | None = None,
) -> SupportListResponse:
    ts = now or datetime.now(UTC)
    async with scoped(db, actor, "support.read", actor.subject) as session:
        local_day, _, _ = await _principal_local_day(session, actor.subject, ts)
        rows = (
            await session.execute(
                text(
                    "SELECT id, effect_id, kind, circle_id, contract_id, sender_id, "
                    "target_id, message, local_date, created_at "
                    "FROM support.support_actions "
                    "ORDER BY created_at DESC LIMIT 50"
                )
            )
        ).all()
        rec_row = (
            await session.execute(
                text(
                    "SELECT count AS cnt, cap FROM support.daily_counters "
                    "WHERE party_id = :pid AND kind = 'nudge_received' "
                    "AND local_date = :d AND scope = 'global'"
                ),
                {"pid": actor.subject, "d": local_day},
            )
        ).first()
        sent_row = (
            await session.execute(
                text(
                    "SELECT count AS cnt, cap FROM support.daily_counters "
                    "WHERE party_id = :pid AND kind = 'nudge_sent' "
                    "AND local_date = :d AND scope = 'global'"
                ),
                {"pid": actor.subject, "d": local_day},
            )
        ).first()

        rem_receive = (
            int(rec_row.cap) - int(rec_row.cnt)
            if rec_row is not None
            else MAX_NUDGES_RECEIVED_CEILING
        )
        rem_send = (
            int(sent_row.cap) - int(sent_row.cnt)
            if sent_row is not None
            else MAX_NUDGES_SENT_PER_HELPER_DAY
        )

        actions: list[SupportActionView] = []
        for r in rows:
            kind_str = str(r.kind)
            kind_val: SupportKind = (
                "nudge"
                if kind_str == "nudge"
                else ("reminder" if kind_str == "reminder" else "partner_alert")
            )
            actions.append(
                SupportActionView(
                    action_id=UUID(str(r.id)),
                    effect_id=UUID(str(r.effect_id)),
                    kind=kind_val,
                    circle_id=UUID(str(r.circle_id)),
                    contract_id=UUID(str(r.contract_id)) if r.contract_id is not None else None,
                    sender_id=UUID(str(r.sender_id)) if r.sender_id is not None else None,
                    target_id=UUID(str(r.target_id)),
                    message=str(r.message),
                    local_date=r.local_date,
                    created_at=r.created_at,
                )
            )
        return SupportListResponse(
            actions=actions,
            remaining_nudge_receive_today=max(0, rem_receive),
            remaining_nudge_send_today=max(0, rem_send),
        )


async def _support_action_audience(
    session: AsyncSession, event: Event
) -> list[InboxDeliveryTarget]:
    row = (
        await session.execute(
            text(
                "SELECT id, circle_id, sender_id, target_id, kind, status "
                "FROM support.support_actions WHERE id = :id"
            ),
            {"id": event.resource_id},
        )
    ).first()
    if row is None or str(row.status) != "sent":
        return []
    if row.sender_id is not None:
        blocked = (
            await session.execute(
                text(
                    "SELECT 1 FROM safety.user_blocks "
                    "WHERE (blocker_id = :a AND blocked_id = :b) "
                    "OR (blocker_id = :b AND blocked_id = :a) LIMIT 1"
                ),
                {"a": row.sender_id, "b": row.target_id},
            )
        ).first()
        if blocked is not None:
            return []
    return [
        InboxDeliveryTarget(
            principal_id=UUID(str(row.target_id)),
            category="support",
            target_kind="support_action",
            target_id=UUID(str(row.id)),
            actor_id=UUID(str(row.sender_id)) if row.sender_id is not None else None,
            summary="You received a support message.",
        )
    ]


def register_support_safety() -> None:
    register_audience_resolver("support.action.sent", _support_action_audience)
