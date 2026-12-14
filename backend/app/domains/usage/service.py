"""Isolated S36 usage ingestion, validation, and scoped peer projection service."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.authorization.consent import evaluate_grant
from app.domains.usage.wire import (
    PeerAppUsageProjection,
    PeerProjectionState,
    PeerUsageSummaryOut,
    UsageCoverageWire,
    UsageDayIngestOut,
    UsageDayPutIn,
)

DAILY_RETENTION_DAYS = 30
STALE_THRESHOLD = timedelta(minutes=30)


async def _owner_today(
    session: AsyncSession, owner_id: UUID, now: datetime
) -> tuple[date, datetime]:
    row = (
        await session.execute(
            text(
                "SELECT zone FROM profile.zone_periods "
                "WHERE principal_id = :pid AND effective_from <= :now "
                "ORDER BY effective_from DESC LIMIT 1"
            ),
            {"pid": owner_id, "now": now},
        )
    ).first()
    tz_name = str(row.zone) if row is not None else "UTC"
    tz = ZoneInfo(tz_name)
    local_now = now.astimezone(tz)
    start_of_day = local_now.replace(hour=0, minute=0, second=0, microsecond=0)
    return local_now.date(), start_of_day


async def enroll_test_source(
    session: AsyncSession,
    *,
    owner_id: UUID,
    device_generation: str,
    now: datetime | None = None,
) -> UUID:
    ts = now or datetime.now(UTC)
    owner_today, _ = await _owner_today(session, owner_id, ts)
    pending_rebind = (
        await session.execute(
            text(
                "SELECT rebind_after_local_date FROM usage.usage_sources "
                "WHERE owner_id = :oid AND rebind_after_local_date IS NOT NULL "
                "AND rebind_after_local_date > :today LIMIT 1"
            ),
            {"oid": owner_id, "today": owner_today},
        )
    ).first()
    if pending_rebind is not None:
        raise HTTPException(status_code=409, detail="source_rebind_next_local_day")

    await session.execute(
        text(
            "UPDATE usage.usage_sources SET is_designated = false "
            "WHERE owner_id = :oid AND is_designated = true"
        ),
        {"oid": owner_id},
    )
    source_id = uuid4()
    await session.execute(
        text(
            "INSERT INTO usage.usage_sources "
            "(id, owner_id, device_generation, is_designated, enrolled_at, "
            "is_test_only, purge_after) "
            "VALUES (:id, :oid, :gen, true, :now, true, :purge) "
            "ON CONFLICT (owner_id, device_generation) DO UPDATE SET "
            "is_designated = true, withdrawn_at = NULL, "
            "rebind_after_local_date = NULL, purge_after = EXCLUDED.purge_after"
        ),
        {
            "id": source_id,
            "oid": owner_id,
            "gen": device_generation,
            "now": ts,
            "purge": ts + timedelta(days=DAILY_RETENTION_DAYS),
        },
    )
    row = (
        await session.execute(
            text(
                "SELECT id FROM usage.usage_sources "
                "WHERE owner_id = :oid AND device_generation = :gen"
            ),
            {"oid": owner_id, "gen": device_generation},
        )
    ).one()
    return UUID(str(row.id))


async def withdraw_test_source(
    session: AsyncSession,
    *,
    owner_id: UUID,
    device_generation: str,
    now: datetime | None = None,
) -> date:
    ts = now or datetime.now(UTC)
    owner_today, _ = await _owner_today(session, owner_id, ts)
    rebind_date = owner_today + timedelta(days=1)
    res = await session.execute(
        text(
            "UPDATE usage.usage_sources "
            "SET is_designated = false, withdrawn_at = :now, rebind_after_local_date = :rebind "
            "WHERE owner_id = :oid AND device_generation = :gen "
            "RETURNING id"
        ),
        {"oid": owner_id, "gen": device_generation, "now": ts, "rebind": rebind_date},
    )
    if res.first() is None:
        raise HTTPException(status_code=404, detail="usage_source_not_found")
    return rebind_date


async def upsert_usage_day(
    session: AsyncSession,
    *,
    owner_id: UUID,
    local_date: date,
    payload: UsageDayPutIn,
    now: datetime | None = None,
) -> UsageDayIngestOut:
    ts = now or datetime.now(UTC)
    owner_today, start_of_day = await _owner_today(session, owner_id, ts)
    if local_date > owner_today:
        raise HTTPException(status_code=409, detail="future_local_date")
    if payload.as_of > ts + timedelta(minutes=5):
        raise HTTPException(status_code=422, detail="invalid_as_of_future")

    source = (
        await session.execute(
            text(
                "SELECT id, is_designated, withdrawn_at, is_test_only "
                "FROM usage.usage_sources "
                "WHERE owner_id = :oid AND device_generation = :gen"
            ),
            {"oid": owner_id, "gen": payload.generation},
        )
    ).first()
    if source is None or not bool(source.is_designated) or source.withdrawn_at is not None:
        raise HTTPException(status_code=409, detail="undesignated_or_withdrawn_source")
    if not bool(source.is_test_only):
        raise HTTPException(status_code=403, detail="live_source_blocked_before_p1")

    if payload.observed_seconds is not None and local_date == owner_today:
        elapsed = int((ts - start_of_day).total_seconds()) + 300
        if payload.observed_seconds > max(0, elapsed):
            raise HTTPException(status_code=422, detail="observed_seconds_exceeds_elapsed_day")

    existing = (
        await session.execute(
            text(
                "SELECT id, revision FROM usage.usage_days "
                "WHERE owner_id = :oid AND device_generation = :gen AND local_date = :d "
                "FOR UPDATE"
            ),
            {"oid": owner_id, "gen": payload.generation, "d": local_date},
        )
    ).first()
    if existing is not None and int(existing.revision) >= payload.revision:
        raise HTTPException(status_code=409, detail="stale_revision")

    is_closed_day = local_date < owner_today
    effective_coverage: UsageCoverageWire = payload.coverage
    if payload.has_anomaly and effective_coverage == "COMPLETE":
        effective_coverage = "PARTIAL"
    if payload.observed_seconds is None and effective_coverage == "COMPLETE":
        effective_coverage = "UNKNOWN"

    is_complete_for_ranking = (
        is_closed_day
        and effective_coverage == "COMPLETE"
        and not payload.has_anomaly
        and payload.observed_seconds is not None
    )

    usage_day_id = UUID(str(existing.id)) if existing is not None else uuid4()
    purge_after = ts + timedelta(days=DAILY_RETENTION_DAYS)

    await session.execute(
        text(
            "INSERT INTO usage.usage_days "
            "(id, owner_id, source_id, device_generation, local_date, revision, "
            "observed_seconds, coverage, as_of, is_closed_day, is_self_reported, "
            "has_anomaly, is_test_only, purge_after) "
            "VALUES (:id, :oid, :sid, :gen, :d, :rev, :obs, :cov, :as_of, "
            ":closed, true, :anom, true, :purge) "
            "ON CONFLICT (owner_id, device_generation, local_date) DO UPDATE SET "
            "revision = EXCLUDED.revision, observed_seconds = EXCLUDED.observed_seconds, "
            "coverage = EXCLUDED.coverage, as_of = EXCLUDED.as_of, "
            "is_closed_day = EXCLUDED.is_closed_day, has_anomaly = EXCLUDED.has_anomaly, "
            "purge_after = EXCLUDED.purge_after"
        ),
        {
            "id": usage_day_id,
            "oid": owner_id,
            "sid": source.id,
            "gen": payload.generation,
            "d": local_date,
            "rev": payload.revision,
            "obs": payload.observed_seconds,
            "cov": effective_coverage,
            "as_of": payload.as_of,
            "closed": is_closed_day,
            "anom": payload.has_anomaly,
            "purge": purge_after,
        },
    )

    await session.execute(
        text(
            "INSERT INTO usage.activity_signals "
            "(usage_day_id, owner_id, last_foreground_at, last_keyguard_hidden_at, "
            "last_screen_interactive_at, purge_after) "
            "VALUES (:udid, :oid, :fg, :kg, :si, :purge) "
            "ON CONFLICT (usage_day_id) DO UPDATE SET "
            "last_foreground_at = EXCLUDED.last_foreground_at, "
            "last_keyguard_hidden_at = EXCLUDED.last_keyguard_hidden_at, "
            "last_screen_interactive_at = EXCLUDED.last_screen_interactive_at, "
            "purge_after = EXCLUDED.purge_after"
        ),
        {
            "udid": usage_day_id,
            "oid": owner_id,
            "fg": payload.last_foreground_at,
            "kg": payload.last_keyguard_hidden_at,
            "si": payload.last_screen_interactive_at,
            "purge": purge_after,
        },
    )

    await session.execute(
        text("DELETE FROM usage.app_usage WHERE usage_day_id = :udid"),
        {"udid": usage_day_id},
    )
    for app in payload.allowed_details:
        await session.execute(
            text(
                "INSERT INTO usage.app_usage "
                "(id, usage_day_id, owner_id, app_package, observed_seconds, "
                "last_used_at, purge_after) "
                "VALUES (:id, :udid, :oid, :pkg, :obs, :lu, :purge)"
            ),
            {
                "id": uuid4(),
                "udid": usage_day_id,
                "oid": owner_id,
                "pkg": app.app_package,
                "obs": app.observed_seconds,
                "lu": app.last_used_at,
                "purge": purge_after,
            },
        )

    return UsageDayIngestOut(
        usage_day_id=usage_day_id,
        local_date=local_date,
        revision=payload.revision,
        effective_coverage=effective_coverage,
        is_complete_for_ranking=is_complete_for_ranking,
        is_self_reported=True,
    )


async def get_contract_usage_projection(
    session: AsyncSession,
    *,
    actor_id: UUID,
    contract_id: UUID,
    local_date: date,
    now: datetime | None = None,
) -> PeerUsageSummaryOut:
    ts = now or datetime.now(UTC)
    contract = (
        await session.execute(
            text("SELECT circle_id, doer_id, helper_id, state FROM usage.contract_pair(:cid)"),
            {"cid": contract_id},
        )
    ).first()
    if contract is None or UUID(str(contract.helper_id)) != actor_id:
        raise HTTPException(status_code=404, detail="contract_not_found")

    circle_id = UUID(str(contract.circle_id))
    doer_id = UUID(str(contract.doer_id))

    allow_total = await evaluate_grant(
        session, circle_id=circle_id, doer_id=doer_id, helper_id=actor_id, scope="total"
    )
    allow_named_app = await evaluate_grant(
        session, circle_id=circle_id, doer_id=doer_id, helper_id=actor_id, scope="named_app"
    )
    allow_last_used = await evaluate_grant(
        session, circle_id=circle_id, doer_id=doer_id, helper_id=actor_id, scope="last_used"
    )
    allow_unlock = await evaluate_grant(
        session,
        circle_id=circle_id,
        doer_id=doer_id,
        helper_id=actor_id,
        scope="unlock_indicator",
    )
    allow_active = await evaluate_grant(
        session,
        circle_id=circle_id,
        doer_id=doer_id,
        helper_id=actor_id,
        scope="active_indicator",
    )

    if not any([allow_total, allow_named_app, allow_last_used, allow_unlock, allow_active]):
        return PeerUsageSummaryOut(contract_id=contract_id, local_date=local_date, state="hidden")

    day_row = (
        await session.execute(
            text(
                "SELECT d.id, d.observed_seconds, d.coverage, d.as_of, "
                "s.last_foreground_at, s.last_keyguard_hidden_at, s.last_screen_interactive_at "
                "FROM usage.usage_days d "
                "LEFT JOIN usage.activity_signals s ON s.usage_day_id = d.id "
                "WHERE d.owner_id = :oid AND d.local_date = :d AND d.is_test_only = true "
                "ORDER BY d.as_of DESC LIMIT 1"
            ),
            {"oid": doer_id, "d": local_date},
        )
    ).first()
    if day_row is None or str(day_row.coverage) in ("UNKNOWN", "DENIED"):
        return PeerUsageSummaryOut(
            contract_id=contract_id, local_date=local_date, state="unavailable"
        )

    as_of: datetime = day_row.as_of
    state: PeerProjectionState = "stale" if (ts - as_of) > STALE_THRESHOLD else "available"
    cov = str(day_row.coverage)
    coverage_wire: UsageCoverageWire = (
        "COMPLETE" if cov == "COMPLETE" else ("PARTIAL" if cov == "PARTIAL" else "UNKNOWN")
    )

    apps: list[PeerAppUsageProjection] = []
    if allow_named_app:
        # Hidden apps are excluded in SQL projection so hidden packages never cross the boundary.
        app_rows = (
            await session.execute(
                text(
                    "SELECT a.app_package, a.observed_seconds, a.last_used_at "
                    "FROM usage.app_usage a "
                    "WHERE a.usage_day_id = :udid "
                    "AND NOT usage.is_hidden_app(:oid, a.app_package) "
                    "ORDER BY a.observed_seconds DESC"
                ),
                {"udid": day_row.id, "oid": doer_id},
            )
        ).all()
        for ar in app_rows:
            apps.append(
                PeerAppUsageProjection(
                    app_package=str(ar.app_package),
                    observed_seconds=int(ar.observed_seconds),
                    last_used_at=ar.last_used_at if allow_last_used else None,
                )
            )

    return PeerUsageSummaryOut(
        contract_id=contract_id,
        local_date=local_date,
        state=state,
        total_observed_seconds=int(day_row.observed_seconds)
        if allow_total and day_row.observed_seconds is not None
        else None,
        totals_include_hidden_disclosure=allow_total,
        coverage=coverage_wire,
        as_of=as_of,
        last_used_at=day_row.last_foreground_at if allow_last_used else None,
        last_keyguard_hidden_at=day_row.last_keyguard_hidden_at if allow_unlock else None,
        last_screen_interactive_at=day_row.last_screen_interactive_at if allow_active else None,
        apps=apps,
    )
