"""Live PostgreSQL + Redis + FastAPI integration tests for S40 timeout queue."""

from __future__ import annotations

import asyncio
import json
import secrets
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import psycopg
import pytest
from alembic import command
from alembic.config import Config
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import HTTPException
from psycopg import sql
from testcontainers.core.container import DockerContainer

from app.core.db.runtime import Database
from app.core.security.context import Actor, scoped
from app.domains.timeouts.queue.service import (
    cancel_queued_timeout,
    enqueue_or_activate_timeout,
    promote_next_timeout,
)
from app.domains.timeouts.service import override_timeout_lease
from app.domains.timeouts.wire import TimeoutCreateIn, TimeoutLeaseOut
from app.main import create_app

ROOT = Path(__file__).resolve().parents[4]


def _rsa_pem_pair() -> tuple[str, str]:
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    priv = key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    ).decode()
    pub = (
        key.public_key()
        .public_bytes(
            serialization.Encoding.PEM,
            serialization.PublicFormat.SubjectPublicKeyInfo,
        )
        .decode()
    )
    return priv, pub


def test_timeout_queue_revalidation_live(monkeypatch: pytest.MonkeyPatch) -> None:
    with asyncio.Runner(loop_factory=asyncio.SelectorEventLoop) as runner:
        runner.run(_exercise_queue_live(monkeypatch))


async def _exercise_queue_live(monkeypatch: pytest.MonkeyPatch) -> None:
    secret = secrets.token_hex(32)
    redis_secret = secrets.token_hex(32)
    priv_pem, pub_pem = _rsa_pem_pair()
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("APP_SECRET", secrets.token_hex(32))
    monkeypatch.setenv("DB_HOST", "127.0.0.1")
    monkeypatch.setenv("REDIS_HOST", "127.0.0.1")
    monkeypatch.setenv("REDIS_PASSWORD", redis_secret)
    monkeypatch.setenv("LIMIT_HMAC_KEY", secrets.token_hex(32))
    monkeypatch.setenv("OTP_HMAC_KEY", secrets.token_hex(32))
    monkeypatch.setenv("REFRESH_HMAC_KEY", secrets.token_hex(32))
    monkeypatch.setenv("SAFETY_LIMIT_PER_MINUTE", "120")
    monkeypatch.setenv("JWT_ISSUER", "risecircle-test")
    monkeypatch.setenv("JWT_AUDIENCE", "risecircle-api")
    monkeypatch.setenv("JWT_PRIVATE_KEY", priv_pem)
    monkeypatch.setenv("JWT_PUBLIC_KEYS", json.dumps({"test-s40": pub_pem}))
    monkeypatch.setenv("JWT_ACTIVE_KID", "test-s40")

    pg_box = DockerContainer("postgres:17.6-bookworm").with_exposed_ports(5432)
    pg_box.with_env("POSTGRES_PASSWORD", secret).with_env("POSTGRES_DB", "rise_test")
    redis_box = (
        DockerContainer("redis:7.4.12-bookworm")
        .with_exposed_ports(6379)
        .with_command(f"redis-server --requirepass {redis_secret}")
    )

    with pg_box, redis_box:
        db_port = int(pg_box.get_exposed_port(5432))
        redis_port = int(redis_box.get_exposed_port(6379))
        monkeypatch.setenv("DB_PORT", str(db_port))
        monkeypatch.setenv("REDIS_PORT", str(redis_port))

        for _ in range(60):
            try:
                admin = psycopg.connect(
                    host="127.0.0.1",
                    port=db_port,
                    dbname="rise_test",
                    user="postgres",
                    password=secret,
                    autocommit=True,
                )
                break
            except psycopg.OperationalError:
                time.sleep(0.25)
        else:
            raise AssertionError("postgres unreachable")

        with admin:
            admin.execute((ROOT / "ops/compose/bootstrap.sql").read_text())
            for role in ("api", "worker", "restricted_admin", "migrator"):
                password = secrets.token_hex(32)
                monkeypatch.setenv("DB_" + role.upper() + "_PASSWORD", password)
                admin.execute(
                    sql.SQL("ALTER ROLE {} PASSWORD {}").format(
                        sql.Identifier(role), sql.Literal(password)
                    )
                )

            cfg = Config(str(ROOT / "backend" / "alembic.ini"))
            cfg.set_main_option("script_location", str(ROOT / "backend" / "migrations"))
            command.upgrade(cfg, "head")
            command.check(cfg)
            monkeypatch.delenv("DB_MIGRATOR_PASSWORD", raising=False)

            doer_id = uuid4()
            helper_id = uuid4()
            circle_id = uuid4()
            contract_id = uuid4()
            ep_id = uuid4()
            t0 = datetime(2026, 12, 14, 12, 0, tzinfo=UTC)

            with (
                psycopg.connect(
                    host="127.0.0.1",
                    port=db_port,
                    user="postgres",
                    password=secret,
                    dbname="rise_test",
                ) as owner_conn,
                owner_conn.transaction(),
            ):
                owner_conn.execute("SET LOCAL ROLE rise_owner")
                for pid in (doer_id, helper_id):
                    owner_conn.execute(
                        "INSERT INTO identity.principals"
                        "(id, kind, state, created_at, activated_at) "
                        "VALUES (%s, 'user', 'active', clock_timestamp(), clock_timestamp())",
                        (pid,),
                    )
                    owner_conn.execute(
                        "INSERT INTO profile.zone_periods"
                        "(id, principal_id, zone, effective_from, week_key) "
                        "VALUES (%s, %s, 'UTC', '2026-01-01T00:00:00Z', '2026-W50')",
                        (uuid4(), pid),
                    )
                owner_conn.execute(
                    "INSERT INTO circles.circles"
                    "(id, name_display, name_normalized, capacity, leader_id, invite_secret_hash) "
                    "VALUES (%s, 'Queue Circle', 'queue circle', 8, %s, 'h')",
                    (circle_id, doer_id),
                )
                owner_conn.execute(
                    "INSERT INTO circles.membership_periods"
                    "(id, circle_id, principal_id, role, joined_at) "
                    "VALUES (%s, %s, %s, 'leader', clock_timestamp() - interval '1 hour'), "
                    "(%s, %s, %s, 'member', clock_timestamp() - interval '1 hour')",
                    (uuid4(), circle_id, doer_id, uuid4(), circle_id, helper_id),
                )
                owner_conn.execute(
                    "INSERT INTO consent.contracts "
                    "(id, circle_id, doer_id, helper_id, current_version, state, expires_at) "
                    "VALUES (%s, %s, %s, %s, 1, 'active', clock_timestamp() + interval '7 days')",
                    (contract_id, circle_id, doer_id, helper_id),
                )
                owner_conn.execute(
                    "INSERT INTO consent.contract_versions "
                    "(id, contract_id, version, conditions, expires_at, state, decided_at) "
                    "VALUES (%s, %s, 1, '{}'::jsonb, clock_timestamp() + interval '7 days', "
                    "'active', clock_timestamp())",
                    (uuid4(), contract_id),
                )
                owner_conn.execute(
                    "INSERT INTO consent.contract_scopes (contract_id, version, scope, enabled) "
                    "VALUES (%s, 1, 'timeout', true)",
                    (contract_id,),
                )
                owner_conn.execute("SELECT set_config('rise.actor', %s, true)", (str(doer_id),))
                owner_conn.execute(
                    "INSERT INTO interventions.episodes "
                    "(id, doer_id, app_package, local_date, last_revision, highest_stage) "
                    "VALUES (%s, %s, 'com.example.video', %s, 4, 4)",
                    (ep_id, doer_id, t0.date()),
                )

            app = create_app()
            async with app.router.lifespan_context(app):
                db: Database = app.state.database
                try:
                    await _run_queue_checks(db, helper_id, doer_id, contract_id, ep_id, t0)
                    await _run_queue_race_and_ordering_checks(
                        db=db, db_port=db_port, secret=secret, t0=t0
                    )
                except Exception:
                    import traceback

                    traceback.print_exc()
                    raise


async def _run_queue_checks(
    db: Database,
    helper_id: object,
    doer_id: object,
    contract_id: object,
    ep_id: object,
    t0: datetime,
) -> None:
    from uuid import UUID

    assert isinstance(helper_id, UUID) and isinstance(doer_id, UUID)
    assert isinstance(contract_id, UUID) and isinstance(ep_id, UUID)
    helper_actor = Actor(subject=helper_id)
    doer_actor = Actor(subject=doer_id)
    if True:
        # 1. Activate first lease
        async with scoped(db, helper_actor, "timeouts.create", contract_id) as session:
            l1 = await enqueue_or_activate_timeout(
                session,
                helper_id=helper_id,
                contract_id=contract_id,
                payload=TimeoutCreateIn(
                    app_ref="com.example.video",
                    duration_seconds=120,
                    episode_id=ep_id,
                    version=1,
                ),
                now=t0,
            )
            assert l1.queued is False
            assert l1.status == "active"

        # 2. Enqueue 2nd request while active -> queued=True, position=1
        rk2 = uuid4()
        async with scoped(db, helper_actor, "timeouts.create", contract_id) as session:
            q1 = await enqueue_or_activate_timeout(
                session,
                helper_id=helper_id,
                contract_id=contract_id,
                payload=TimeoutCreateIn(
                    app_ref="com.example.video",
                    duration_seconds=120,
                    episode_id=ep_id,
                    version=1,
                    activation_id=rk2,
                ),
                now=t0 + timedelta(seconds=10),
            )
            assert q1.queued is True
            assert q1.position == 1
            assert q1.status == "waiting"

        # 3. Duplicate request_key is idempotent; 3rd distinct request hits queue_full (409)
        async with scoped(db, helper_actor, "timeouts.create", contract_id) as session:
            q1_dup = await enqueue_or_activate_timeout(
                session,
                helper_id=helper_id,
                contract_id=contract_id,
                payload=TimeoutCreateIn(
                    app_ref="com.example.video",
                    duration_seconds=120,
                    episode_id=ep_id,
                    version=1,
                    activation_id=rk2,
                ),
                now=t0 + timedelta(seconds=12),
            )
            assert q1_dup.lease_id == q1.lease_id

            with pytest.raises(HTTPException) as exc_full:
                await enqueue_or_activate_timeout(
                    session,
                    helper_id=helper_id,
                    contract_id=contract_id,
                    payload=TimeoutCreateIn(
                        app_ref="com.example.video",
                        duration_seconds=120,
                        episode_id=ep_id,
                        version=1,
                    ),
                    now=t0 + timedelta(seconds=15),
                )
            assert exc_full.value.status_code == 409

        # 4. Promote after l1 expires -> becomes active & debits 2nd daily timeout
        async with scoped(db, doer_actor, "timeouts.promote", doer_id) as session:
            promoted = await promote_next_timeout(
                session,
                doer_id=doer_id,
                app_package="com.example.video",
                now=t0 + timedelta(seconds=130),
            )
            assert promoted is not None
            assert promoted.status == "active"
            assert promoted.remaining_daily_timeouts == 0

        # 5. Enqueue while promoted lease active, then override -> waiting queue cancelled!
        async with scoped(db, helper_actor, "timeouts.create", contract_id) as session:
            q2 = await enqueue_or_activate_timeout(
                session,
                helper_id=helper_id,
                contract_id=contract_id,
                payload=TimeoutCreateIn(
                    app_ref="com.example.video",
                    duration_seconds=120,
                    episode_id=ep_id,
                    version=1,
                ),
                now=t0 + timedelta(seconds=140),
            )
            assert q2.queued is True

        async with scoped(db, doer_actor, "timeouts.override", promoted.lease_id) as session:
            await override_timeout_lease(
                session,
                doer_id=doer_id,
                lease_id=promoted.lease_id,
                now=t0 + timedelta(seconds=150),
            )

        # Cancelling already-override-cancelled queue entry returns 404
        async with scoped(db, helper_actor, "timeouts.cancel", q2.lease_id) as session:
            with pytest.raises(HTTPException) as exc_gone:
                await cancel_queued_timeout(session, actor_id=helper_id, queue_id=q2.lease_id)
            assert exc_gone.value.status_code == 404


def _seed_queue_pair(
    *,
    db_port: int,
    secret: str,
    label: str,
    t0: datetime,
    include_games: bool = False,
) -> tuple[object, object, object, object, object]:
    doer_id = uuid4()
    helper_id = uuid4()
    circle_id = uuid4()
    contract_id = uuid4()
    ep_video_id = uuid4()
    ep_games_id = uuid4()
    with (
        psycopg.connect(
            host="127.0.0.1",
            port=db_port,
            user="postgres",
            password=secret,
            dbname="rise_test",
        ) as owner_conn,
        owner_conn.transaction(),
    ):
        owner_conn.execute("SET LOCAL ROLE rise_owner")
        for pid in (doer_id, helper_id):
            owner_conn.execute(
                "INSERT INTO identity.principals"
                "(id, kind, state, created_at, activated_at) "
                "VALUES (%s, 'user', 'active', clock_timestamp(), clock_timestamp())",
                (pid,),
            )
            owner_conn.execute(
                "INSERT INTO profile.zone_periods"
                "(id, principal_id, zone, effective_from, week_key) "
                "VALUES (%s, %s, 'UTC', '2026-01-01T00:00:00Z', '2026-W50')",
                (uuid4(), pid),
            )
        owner_conn.execute(
            "INSERT INTO circles.circles"
            "(id, name_display, name_normalized, capacity, leader_id, invite_secret_hash) "
            "VALUES (%s, %s, %s, 8, %s, 'h')",
            (circle_id, f"Queue Circle {label}", f"queue circle {label.lower()}", doer_id),
        )
        owner_conn.execute(
            "INSERT INTO circles.membership_periods"
            "(id, circle_id, principal_id, role, joined_at) "
            "VALUES (%s, %s, %s, 'leader', clock_timestamp() - interval '1 hour'), "
            "(%s, %s, %s, 'member', clock_timestamp() - interval '1 hour')",
            (uuid4(), circle_id, doer_id, uuid4(), circle_id, helper_id),
        )
        owner_conn.execute(
            "INSERT INTO consent.contracts "
            "(id, circle_id, doer_id, helper_id, current_version, state, expires_at) "
            "VALUES (%s, %s, %s, %s, 1, 'active', clock_timestamp() + interval '7 days')",
            (contract_id, circle_id, doer_id, helper_id),
        )
        owner_conn.execute(
            "INSERT INTO consent.contract_versions "
            "(id, contract_id, version, conditions, expires_at, state, decided_at) "
            "VALUES (%s, %s, 1, '{}'::jsonb, clock_timestamp() + interval '7 days', "
            "'active', clock_timestamp())",
            (uuid4(), contract_id),
        )
        owner_conn.execute(
            "INSERT INTO consent.contract_scopes (contract_id, version, scope, enabled) "
            "VALUES (%s, 1, 'timeout', true)",
            (contract_id,),
        )
        owner_conn.execute("SELECT set_config('rise.actor', %s, true)", (str(doer_id),))
        owner_conn.execute(
            "INSERT INTO interventions.episodes "
            "(id, doer_id, app_package, local_date, last_revision, highest_stage) "
            "VALUES (%s, %s, 'com.example.video', %s, 4, 4)",
            (ep_video_id, doer_id, t0.date()),
        )
        if include_games:
            owner_conn.execute(
                "INSERT INTO interventions.episodes "
                "(id, doer_id, app_package, local_date, last_revision, highest_stage) "
                "VALUES (%s, %s, 'com.example.games', %s, 4, 4)",
                (ep_games_id, doer_id, t0.date()),
            )
    return doer_id, helper_id, contract_id, ep_video_id, ep_games_id


async def _run_queue_race_and_ordering_checks(
    *,
    db: Database,
    db_port: int,
    secret: str,
    t0: datetime,
) -> None:
    from uuid import UUID

    from sqlalchemy import text

    worker_a = Database("worker")
    worker_b = Database("worker")
    try:
        # 6. Verify deterministic FIFO & single-slot waiting indexes exist
        with (
            psycopg.connect(
                host="127.0.0.1",
                port=db_port,
                user="postgres",
                password=secret,
                dbname="rise_test",
            ) as owner_conn,
            owner_conn.transaction(),
        ):
            idx_rows = owner_conn.execute(
                "SELECT indexname, indexdef FROM pg_indexes "
                "WHERE schemaname = 'timeouts' AND tablename = 'timeout_queue'"
            ).fetchall()
            idx_map = {str(name): str(defn) for name, defn in idx_rows}
            assert "ix_timeout_queue_fifo" in idx_map
            assert "(created_at, id)" in idx_map["ix_timeout_queue_fifo"]
            assert "ix_timeout_queue_waiting_doer_app" in idx_map
            assert "UNIQUE" in idx_map["ix_timeout_queue_waiting_doer_app"]

        # 7. Concurrent enqueue race + two-worker promotion race (single receipt)
        d2, h2, k2, ep2, _ = _seed_queue_pair(db_port=db_port, secret=secret, label="Race2", t0=t0)
        assert isinstance(d2, UUID) and isinstance(h2, UUID)
        assert isinstance(k2, UUID) and isinstance(ep2, UUID)
        h2_actor = Actor(subject=h2)

        async with scoped(db, h2_actor, "timeouts.create", k2) as session:
            base2 = await enqueue_or_activate_timeout(
                session,
                helper_id=h2,
                contract_id=k2,
                payload=TimeoutCreateIn(
                    app_ref="com.example.video",
                    duration_seconds=120,
                    episode_id=ep2,
                    version=1,
                ),
                now=t0,
            )
            assert base2.queued is False

        async def _try_enqueue(rk: UUID) -> TimeoutLeaseOut:
            async with scoped(db, h2_actor, "timeouts.create", k2) as session:
                return await enqueue_or_activate_timeout(
                    session,
                    helper_id=h2,
                    contract_id=k2,
                    payload=TimeoutCreateIn(
                        app_ref="com.example.video",
                        duration_seconds=120,
                        episode_id=ep2,
                        version=1,
                        activation_id=rk,
                    ),
                    now=t0 + timedelta(seconds=10),
                )

        enq_results = await asyncio.gather(
            _try_enqueue(uuid4()), _try_enqueue(uuid4()), return_exceptions=True
        )
        enq_ok = [r for r in enq_results if isinstance(r, TimeoutLeaseOut)]
        enq_err = [r for r in enq_results if isinstance(r, HTTPException)]
        assert len(enq_ok) == 1
        assert len(enq_err) == 1 and enq_err[0].status_code == 409
        q_win = enq_ok[0]
        assert q_win.queued is True and q_win.position == 1

        async def _worker_promote(
            wdb: Database, target_doer: UUID, app_pkg: str
        ) -> TimeoutLeaseOut | None:
            async with wdb.transaction() as wsession:
                await wsession.execute(
                    text("SELECT set_config('rise.scope', 'worker:timeouts', true)")
                )
                return await promote_next_timeout(
                    wsession,
                    doer_id=target_doer,
                    app_package=app_pkg,
                    now=t0 + timedelta(seconds=130),
                )

        p_a, p_b = await asyncio.gather(
            _worker_promote(worker_a, d2, "com.example.video"),
            _worker_promote(worker_b, d2, "com.example.video"),
        )
        promoted_2 = [p for p in (p_a, p_b) if p is not None]
        assert len(promoted_2) == 1
        assert promoted_2[0].activation_id == q_win.activation_id
        assert promoted_2[0].status == "active"
        assert promoted_2[0].remaining_daily_timeouts == 0

        with (
            psycopg.connect(
                host="127.0.0.1",
                port=db_port,
                user="postgres",
                password=secret,
                dbname="rise_test",
            ) as owner_conn,
            owner_conn.transaction(),
        ):
            owner_conn.execute("SET LOCAL ROLE rise_owner")
            owner_conn.execute("SELECT set_config('rise.scope', 'worker:verify', true)")
            receipt_cnt = owner_conn.execute(
                "SELECT count(*) FROM timeouts.timeout_leases WHERE activation_id = %s",
                (q_win.activation_id,),
            ).fetchone()
            assert receipt_cnt == (1,)
            q2_row = owner_conn.execute(
                "SELECT status, promoted_lease_id FROM timeouts.timeout_queue WHERE id = %s",
                (q_win.lease_id,),
            ).fetchone()
            assert q2_row == ("promoted", promoted_2[0].lease_id)
            dc2 = owner_conn.execute(
                "SELECT count FROM support.daily_counters "
                "WHERE party_id = %s AND kind = 'timeout_received' AND local_date = %s",
                (d2, t0.date()),
            ).fetchone()
            assert dc2 == (2,)

        # 8. Concurrent promotion racing revocation AND second worker
        d3, h3, k3, ep3, _ = _seed_queue_pair(db_port=db_port, secret=secret, label="Race3", t0=t0)
        assert isinstance(d3, UUID) and isinstance(h3, UUID)
        assert isinstance(k3, UUID) and isinstance(ep3, UUID)
        h3_actor = Actor(subject=h3)

        async with scoped(db, h3_actor, "timeouts.create", k3) as session:
            await enqueue_or_activate_timeout(
                session,
                helper_id=h3,
                contract_id=k3,
                payload=TimeoutCreateIn(
                    app_ref="com.example.video",
                    duration_seconds=120,
                    episode_id=ep3,
                    version=1,
                ),
                now=t0,
            )
        async with scoped(db, h3_actor, "timeouts.create", k3) as session:
            q3 = await enqueue_or_activate_timeout(
                session,
                helper_id=h3,
                contract_id=k3,
                payload=TimeoutCreateIn(
                    app_ref="com.example.video",
                    duration_seconds=120,
                    episode_id=ep3,
                    version=1,
                ),
                now=t0 + timedelta(seconds=10),
            )
            assert q3.queued is True

        def _revoke_scope(contract_uuid: UUID) -> None:
            with (
                psycopg.connect(
                    host="127.0.0.1",
                    port=db_port,
                    user="postgres",
                    password=secret,
                    dbname="rise_test",
                ) as owner_conn,
                owner_conn.transaction(),
            ):
                owner_conn.execute("SET LOCAL ROLE rise_owner")
                owner_conn.execute(
                    "UPDATE consent.contract_scopes SET enabled = false "
                    "WHERE contract_id = %s AND scope = 'timeout'",
                    (contract_uuid,),
                )

        pr_a, pr_b, _ = await asyncio.gather(
            _worker_promote(worker_a, d3, "com.example.video"),
            _worker_promote(worker_b, d3, "com.example.video"),
            asyncio.to_thread(_revoke_scope, k3),
        )
        promoted_3 = [p for p in (pr_a, pr_b) if p is not None]
        assert len(promoted_3) in (0, 1)

        with (
            psycopg.connect(
                host="127.0.0.1",
                port=db_port,
                user="postgres",
                password=secret,
                dbname="rise_test",
            ) as owner_conn,
            owner_conn.transaction(),
        ):
            owner_conn.execute("SET LOCAL ROLE rise_owner")
            owner_conn.execute("SELECT set_config('rise.scope', 'worker:verify', true)")
            q3_row = owner_conn.execute(
                "SELECT status, cancel_reason, promoted_lease_id "
                "FROM timeouts.timeout_queue WHERE id = %s",
                (q3.lease_id,),
            ).fetchone()
            leases_3 = owner_conn.execute(
                "SELECT count(*) FROM timeouts.timeout_leases WHERE doer_id = %s",
                (d3,),
            ).fetchone()
            dc3 = owner_conn.execute(
                "SELECT count FROM support.daily_counters "
                "WHERE party_id = %s AND kind = 'timeout_received' AND local_date = %s",
                (d3, t0.date()),
            ).fetchone()
            assert q3_row is not None
            if len(promoted_3) == 0:
                assert q3_row[0] == "denied"
                assert q3_row[1] in ("contract_revoked_or_stale", "grant_or_episode_ineligible")
                assert q3_row[2] is None
                assert leases_3 == (1,)
                assert dc3 == (1,)
            else:
                assert q3_row == ("promoted", None, promoted_3[0].lease_id)
                assert leases_3 == (2,)
                assert dc3 == (2,)

        # 9. Deterministic revocation-before-promotion (grant disabled and contract revoked)
        d4, h4, k4, ep4_video, ep4_games = _seed_queue_pair(
            db_port=db_port, secret=secret, label="Race4", t0=t0, include_games=True
        )
        assert isinstance(d4, UUID) and isinstance(h4, UUID)
        assert isinstance(k4, UUID) and isinstance(ep4_video, UUID) and isinstance(ep4_games, UUID)
        h4_actor = Actor(subject=h4)

        async with scoped(db, h4_actor, "timeouts.create", k4) as session:
            await enqueue_or_activate_timeout(
                session,
                helper_id=h4,
                contract_id=k4,
                payload=TimeoutCreateIn(
                    app_ref="com.example.video",
                    duration_seconds=120,
                    episode_id=ep4_video,
                    version=1,
                ),
                now=t0,
            )
        async with scoped(db, h4_actor, "timeouts.create", k4) as session:
            q4_video = await enqueue_or_activate_timeout(
                session,
                helper_id=h4,
                contract_id=k4,
                payload=TimeoutCreateIn(
                    app_ref="com.example.video",
                    duration_seconds=120,
                    episode_id=ep4_video,
                    version=1,
                ),
                now=t0 + timedelta(seconds=10),
            )
            assert q4_video.queued is True
        async with scoped(db, h4_actor, "timeouts.create", k4) as session:
            await enqueue_or_activate_timeout(
                session,
                helper_id=h4,
                contract_id=k4,
                payload=TimeoutCreateIn(
                    app_ref="com.example.games",
                    duration_seconds=120,
                    episode_id=ep4_games,
                    version=1,
                ),
                now=t0,
            )
        async with scoped(db, h4_actor, "timeouts.create", k4) as session:
            q4_games = await enqueue_or_activate_timeout(
                session,
                helper_id=h4,
                contract_id=k4,
                payload=TimeoutCreateIn(
                    app_ref="com.example.games",
                    duration_seconds=120,
                    episode_id=ep4_games,
                    version=1,
                ),
                now=t0 + timedelta(seconds=10),
            )
            assert q4_games.queued is True

        await asyncio.to_thread(_revoke_scope, k4)
        assert await _worker_promote(worker_a, d4, "com.example.video") is None

        with (
            psycopg.connect(
                host="127.0.0.1",
                port=db_port,
                user="postgres",
                password=secret,
                dbname="rise_test",
            ) as owner_conn,
            owner_conn.transaction(),
        ):
            owner_conn.execute("SET LOCAL ROLE rise_owner")
            owner_conn.execute(
                "UPDATE consent.contracts SET state = 'revoked' WHERE id = %s",
                (k4,),
            )
        assert await _worker_promote(worker_b, d4, "com.example.games") is None

        with (
            psycopg.connect(
                host="127.0.0.1",
                port=db_port,
                user="postgres",
                password=secret,
                dbname="rise_test",
            ) as owner_conn,
            owner_conn.transaction(),
        ):
            owner_conn.execute("SET LOCAL ROLE rise_owner")
            owner_conn.execute("SELECT set_config('rise.scope', 'worker:verify', true)")
            q4_v_row = owner_conn.execute(
                "SELECT status, cancel_reason FROM timeouts.timeout_queue WHERE id = %s",
                (q4_video.lease_id,),
            ).fetchone()
            q4_g_row = owner_conn.execute(
                "SELECT status, cancel_reason FROM timeouts.timeout_queue WHERE id = %s",
                (q4_games.lease_id,),
            ).fetchone()
            assert q4_v_row == ("denied", "grant_or_episode_ineligible")
            assert q4_g_row == ("denied", "contract_revoked_or_stale")
    finally:
        await worker_a.engine.dispose()
        await worker_b.engine.dispose()
