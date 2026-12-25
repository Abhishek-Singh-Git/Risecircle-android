"""Four-stage intervention state machine service (S38)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.authorization.consent import evaluate_grant
from app.core.db.runtime import Database
from app.core.outbox.events import Event, enqueue
from app.core.security.context import Actor, scoped
from app.domains.interventions.wire import (
    EpisodeDismissResponse,
    EpisodeListResponse,
    EpisodeView,
    EvaluateSnapshotIn,
    EvaluateSnapshotOut,
    InterventionRuleItem,
    InterventionRulesPutRequest,
    InterventionRulesResponse,
    StageEffectOut,
)
from app.domains.notifications.registry import is_quiet_hours
from app.domains.support.service import send_partner_alert, send_system_reminder

STALE_OBSERVATION_THRESHOLD = timedelta(minutes=30)
STAGE_COOLDOWN = timedelta(minutes=10)
STAGE_OFFSETS = {1: 0, 2: 10, 3: 20, 4: 30}
STAGE_KINDS = {
    1: "reminder",
    2: "help_request",
    3: "partner_alert",
    4: "timeout_intent",
}


async def get_intervention_rules(db: Database, *, actor: Actor) -> InterventionRulesResponse:
    async with scoped(db, actor, "interventions.rules.read", actor.subject) as session:
        rows = (
            await session.execute(
                text(
                    "SELECT app_package, daily_budget_minutes, enabled "
                    "FROM interventions.intervention_rules "
                    "WHERE doer_id = :did ORDER BY app_package ASC"
                ),
                {"did": actor.subject},
            )
        ).all()
    return InterventionRulesResponse(
        rules=[
            InterventionRuleItem(
                app_package=str(r.app_package),
                daily_budget_minutes=int(r.daily_budget_minutes),
                enabled=bool(r.enabled),
            )
            for r in rows
        ]
    )


async def list_episodes(
    db: Database,
    *,
    actor: Actor,
    include_dismissed: bool = False,
    limit: int = 20,
) -> EpisodeListResponse:
    bounded = max(1, min(limit, 50))
    sql = (
        "SELECT id, app_package, local_date, highest_stage, last_revision, "
        "dismissed_at, last_effect_at, created_at "
        "FROM interventions.episodes "
        "WHERE doer_id = :did "
        + ("" if include_dismissed else "AND dismissed_at IS NULL ")
        + "ORDER BY local_date DESC, created_at DESC LIMIT :lim"
    )
    async with scoped(db, actor, "interventions.episodes.list", actor.subject) as session:
        rows = (await session.execute(text(sql), {"did": actor.subject, "lim": bounded})).all()
    return EpisodeListResponse(
        items=[
            EpisodeView(
                episode_id=UUID(str(r.id)),
                app_package=str(r.app_package),
                local_date=r.local_date,
                highest_stage=int(r.highest_stage),
                last_revision=int(r.last_revision),
                dismissed_at=r.dismissed_at,
                last_effect_at=r.last_effect_at,
                created_at=r.created_at,
            )
            for r in rows
        ]
    )


async def put_intervention_rules(
    db: Database,
    *,
    actor: Actor,
    payload: InterventionRulesPutRequest,
) -> InterventionRulesResponse:
    async with scoped(db, actor, "interventions.rules.write", actor.subject) as session:
        await session.execute(
            text("DELETE FROM interventions.intervention_rules WHERE doer_id = :did"),
            {"did": actor.subject},
        )
        for item in payload.rules:
            await session.execute(
                text(
                    "INSERT INTO interventions.intervention_rules "
                    "(id, doer_id, app_package, daily_budget_minutes, enabled) "
                    "VALUES (:id, :did, :pkg, :budget, :enabled)"
                ),
                {
                    "id": uuid4(),
                    "did": actor.subject,
                    "pkg": item.app_package,
                    "budget": item.daily_budget_minutes,
                    "enabled": item.enabled,
                },
            )
    return InterventionRulesResponse(rules=payload.rules)


async def dismiss_episode(
    db: Database,
    *,
    actor: Actor,
    episode_id: UUID,
    now: datetime | None = None,
) -> EpisodeDismissResponse:
    ts = now or datetime.now(UTC)
    async with scoped(db, actor, "interventions.episode.dismiss", episode_id) as session:
        row = (
            await session.execute(
                text(
                    "UPDATE interventions.episodes "
                    "SET dismissed_at = COALESCE(dismissed_at, :ts) "
                    "WHERE id = :eid AND doer_id = :did "
                    "RETURNING id, dismissed_at"
                ),
                {"eid": episode_id, "did": actor.subject, "ts": ts},
            )
        ).first()
        if row is None:
            raise HTTPException(status_code=404, detail="episode_not_found")
        return EpisodeDismissResponse(
            episode_id=UUID(str(row.id)),
            dismissed_at=row.dismissed_at,
        )


async def evaluate_snapshot(
    session: AsyncSession,
    *,
    snapshot: EvaluateSnapshotIn,
    now: datetime | None = None,
) -> EvaluateSnapshotOut:
    """Deterministic stage evaluation on synthetic test inputs and voluntary reminders only."""
    from app.jobs.registry import EVENTS

    ts = now or datetime.now(UTC)
    if not snapshot.is_synthetic_test:
        raise HTTPException(status_code=403, detail="live_telemetry_blocked_before_p1")

    # Never escalate from missing or stale data.
    if (
        snapshot.coverage in ("UNKNOWN", "DENIED")
        or (ts - snapshot.as_of) > STALE_OBSERVATION_THRESHOLD
    ):
        return EvaluateSnapshotOut(episode_id=None, highest_stage=0, dismissed=False, effects=[])

    rule = (
        await session.execute(
            text(
                "SELECT daily_budget_minutes, enabled "
                "FROM interventions.intervention_rules "
                "WHERE doer_id = :did AND app_package = :pkg"
            ),
            {"did": snapshot.doer_id, "pkg": snapshot.app_package},
        )
    ).first()
    if rule is None or not bool(rule.enabled):
        return EvaluateSnapshotOut(episode_id=None, highest_stage=0, dismissed=False, effects=[])

    budget = int(rule.daily_budget_minutes)

    await session.execute(
        text(
            "INSERT INTO interventions.episodes "
            "(id, doer_id, app_package, local_date, last_revision, highest_stage) "
            "VALUES (:id, :did, :pkg, :d, 0, 0) "
            "ON CONFLICT (doer_id, app_package, local_date) DO NOTHING"
        ),
        {
            "id": uuid4(),
            "did": snapshot.doer_id,
            "pkg": snapshot.app_package,
            "d": snapshot.local_date,
        },
    )

    ep = (
        await session.execute(
            text(
                "SELECT id, last_revision, highest_stage, dismissed_at, last_effect_at "
                "FROM interventions.episodes "
                "WHERE doer_id = :did AND app_package = :pkg AND local_date = :d "
                "FOR UPDATE"
            ),
            {"did": snapshot.doer_id, "pkg": snapshot.app_package, "d": snapshot.local_date},
        )
    ).one()
    episode_id = UUID(str(ep.id))
    highest_stage = int(ep.highest_stage)

    if ep.dismissed_at is not None:
        return EvaluateSnapshotOut(
            episode_id=episode_id, highest_stage=highest_stage, dismissed=True, effects=[]
        )

    if snapshot.revision <= int(ep.last_revision):
        return EvaluateSnapshotOut(
            episode_id=episode_id, highest_stage=highest_stage, dismissed=False, effects=[]
        )

    # Monotonic single-stage step (no catch-up burst) + minimum 10m cooldown between stages.
    next_stage = highest_stage + 1
    if next_stage > 4:
        await session.execute(
            text("UPDATE interventions.episodes SET last_revision = :rev WHERE id = :eid"),
            {"rev": snapshot.revision, "eid": episode_id},
        )
        return EvaluateSnapshotOut(
            episode_id=episode_id, highest_stage=highest_stage, dismissed=False, effects=[]
        )

    threshold = budget + STAGE_OFFSETS[next_stage]
    cooldown_ok = ep.last_effect_at is None or (ts - ep.last_effect_at) >= STAGE_COOLDOWN
    if snapshot.observed_minutes < threshold or not cooldown_ok:
        await session.execute(
            text("UPDATE interventions.episodes SET last_revision = :rev WHERE id = :eid"),
            {"rev": snapshot.revision, "eid": episode_id},
        )
        return EvaluateSnapshotOut(
            episode_id=episode_id, highest_stage=highest_stage, dismissed=False, effects=[]
        )

    tz_raw = (
        await session.execute(
            text("SELECT support.principal_zone(:pid, :now)"),
            {"pid": snapshot.doer_id, "now": ts},
        )
    ).scalar_one()
    doer_zone = str(tz_raw) if tz_raw else "UTC"
    quiet = is_quiet_hours(doer_zone, ts)

    effect_kind = STAGE_KINDS[next_stage]
    effect_id = uuid4()
    status = "skipped_no_grant"

    if next_stage == 1:
        if quiet:
            status = "skipped_quiet"
        else:
            granted = True
            if (
                snapshot.circle_id is not None
                and snapshot.helper_id is not None
                and snapshot.helper_id != snapshot.doer_id
            ):
                granted = await evaluate_grant(
                    session,
                    circle_id=snapshot.circle_id,
                    doer_id=snapshot.doer_id,
                    helper_id=snapshot.helper_id,
                    scope="reminder",
                    app_package=snapshot.app_package,
                )
            if granted and snapshot.circle_id is not None:
                await session.execute(
                    text("SELECT set_config('rise.scope', :s, true)"),
                    {"s": str(snapshot.circle_id)},
                )
                await send_system_reminder(
                    session,
                    circle_id=snapshot.circle_id,
                    contract_id=snapshot.contract_id,
                    target_id=snapshot.doer_id,
                    message=f"Daily budget reached for {snapshot.app_package}.",
                    effect_id=effect_id,
                    now=ts,
                )
                status = "emitted"
            elif granted:
                # Voluntary private local reminder without circle
                status = "emitted"
    elif next_stage == 2:
        if (
            snapshot.circle_id is not None
            and snapshot.helper_id is not None
            and snapshot.helper_id != snapshot.doer_id
        ):
            granted = await evaluate_grant(
                session,
                circle_id=snapshot.circle_id,
                doer_id=snapshot.doer_id,
                helper_id=snapshot.helper_id,
                scope="nudge",
                app_package=snapshot.app_package,
            )
            if granted:
                # Automated escalation only requests help; never fabricates a friend nudge.
                status = "emitted"
    elif next_stage == 3:
        if quiet:
            status = "skipped_quiet"
        elif (
            snapshot.circle_id is not None
            and snapshot.contract_id is not None
            and snapshot.helper_id is not None
            and snapshot.helper_id != snapshot.doer_id
        ):
            try:
                await session.execute(
                    text("SELECT set_config('rise.scope', :s, true)"),
                    {"s": str(snapshot.circle_id)},
                )
                await send_partner_alert(
                    session,
                    circle_id=snapshot.circle_id,
                    contract_id=snapshot.contract_id,
                    target_id=snapshot.doer_id,
                    helper_id=snapshot.helper_id,
                    message="Partner alert: distraction threshold +20m crossed.",
                    effect_id=effect_id,
                    now=ts,
                )
                status = "emitted"
            except HTTPException:
                status = "skipped_no_grant"
    elif next_stage == 4:
        if (
            snapshot.circle_id is not None
            and snapshot.helper_id is not None
            and snapshot.helper_id != snapshot.doer_id
        ):
            granted = await evaluate_grant(
                session,
                circle_id=snapshot.circle_id,
                doer_id=snapshot.doer_id,
                helper_id=snapshot.helper_id,
                scope="timeout",
                app_package=snapshot.app_package,
            )
            if granted:
                status = "pending_intent"

    await session.execute(
        text(
            "INSERT INTO interventions.stage_effects "
            "(id, episode_id, stage, effect_kind, status, observation_revision, effect_id) "
            "VALUES (:id, :eid, :stage, :kind, :status, :rev, :eff_id) "
            "ON CONFLICT (episode_id, stage) DO NOTHING"
        ),
        {
            "id": uuid4(),
            "eid": episode_id,
            "stage": next_stage,
            "kind": effect_kind,
            "status": status,
            "rev": snapshot.revision,
            "eff_id": effect_id,
        },
    )
    await session.execute(
        text(
            "UPDATE interventions.episodes "
            "SET highest_stage = :stage, last_revision = :rev, last_effect_at = :ts "
            "WHERE id = :eid"
        ),
        {"stage": next_stage, "rev": snapshot.revision, "ts": ts, "eid": episode_id},
    )

    await session.execute(
        text("SELECT set_config('rise.scope', :s, true)"),
        {"s": str(snapshot.doer_id)},
    )
    ev = Event(
        event_id=uuid4(),
        stream=snapshot.doer_id,
        seq=int(ts.timestamp() * 1_000_000),
        version=1,
        kind="interventions.stage.evaluated",
        resource_id=episode_id,
        occurred_at=ts,
    )
    await enqueue(session, ev, EVENTS["interventions.stage.evaluated"])

    return EvaluateSnapshotOut(
        episode_id=episode_id,
        highest_stage=next_stage,
        dismissed=False,
        effects=[
            StageEffectOut(
                stage=next_stage,
                effect_kind=effect_kind,
                status=status,
                effect_id=effect_id,
            )
        ],
    )
