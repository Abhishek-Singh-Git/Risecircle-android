"""Live PostgreSQL + Redis + FastAPI integration tests for S39 bounded timeout leases."""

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
from httpx import ASGITransport, AsyncClient
from psycopg import sql
from testcontainers.core.container import DockerContainer

from app.core.db.runtime import Database
from app.core.security.context import Actor, scoped
from app.domains.timeouts.service import (
    create_timeout_lease,
    list_my_timeouts,
    override_timeout_lease,
)
from app.domains.timeouts.wire import TimeoutCreateIn, TimeoutLeaseOut
from app.jobs.expiry.processor import timeout_expiry_effect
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


def test_timeouts_bounded_leases_live(monkeypatch: pytest.MonkeyPatch) -> None:
    with asyncio.Runner(loop_factory=asyncio.SelectorEventLoop) as runner:
        runner.run(_exercise_timeouts_live(monkeypatch))


async def _exercise_timeouts_live(monkeypatch: pytest.MonkeyPatch) -> None:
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
    monkeypatch.setenv("JWT_PUBLIC_KEYS", json.dumps({"test-s39": pub_pem}))
    monkeypatch.setenv("JWT_ACTIVE_KID", "test-s39")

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
            doer2_id = uuid4()
            helper2_id = uuid4()
            circle2_id = uuid4()
            contract2_id = uuid4()
            ep2_id = uuid4()
            ep2_games_id = uuid4()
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
                for pid in (doer_id, helper_id, doer2_id, helper2_id):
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
                for cid, name, did, hid, kid in (
                    (circle_id, "Timeout Circle", doer_id, helper_id, contract_id),
                    (circle2_id, "Timeout Circle 2", doer2_id, helper2_id, contract2_id),
                ):
                    owner_conn.execute(
                        "INSERT INTO circles.circles"
                        "(id, name_display, name_normalized, capacity, leader_id, "
                        "invite_secret_hash) VALUES (%s, %s, %s, 8, %s, 'h')",
                        (cid, name, name.lower(), did),
                    )
                    owner_conn.execute(
                        "INSERT INTO circles.membership_periods"
                        "(id, circle_id, principal_id, role, joined_at) "
                        "VALUES (%s, %s, %s, 'leader', clock_timestamp() - interval '1 hour'), "
                        "(%s, %s, %s, 'member', clock_timestamp() - interval '1 hour')",
                        (uuid4(), cid, did, uuid4(), cid, hid),
                    )
                    owner_conn.execute(
                        "INSERT INTO consent.contracts "
                        "(id, circle_id, doer_id, helper_id, current_version, state, expires_at) "
                        "VALUES (%s, %s, %s, %s, 1, 'active', "
                        "clock_timestamp() + interval '7 days')",
                        (kid, cid, did, hid),
                    )
                    owner_conn.execute(
                        "INSERT INTO consent.contract_versions "
                        "(id, contract_id, version, conditions, expires_at, state, decided_at) "
                        "VALUES (%s, %s, 1, '{}'::jsonb, clock_timestamp() + interval '7 days', "
                        "'active', clock_timestamp())",
                        (uuid4(), kid),
                    )
                    owner_conn.execute(
                        "INSERT INTO consent.contract_scopes "
                        "(contract_id, version, scope, enabled) "
                        "VALUES (%s, 1, 'timeout', true)",
                        (kid,),
                    )
                owner_conn.execute("SELECT set_config('rise.actor', %s, true)", (str(doer_id),))
                owner_conn.execute(
                    "INSERT INTO interventions.episodes "
                    "(id, doer_id, app_package, local_date, last_revision, highest_stage) "
                    "VALUES (%s, %s, 'com.example.video', %s, 4, 4)",
                    (ep_id, doer_id, t0.date()),
                )
                owner_conn.execute("SELECT set_config('rise.actor', %s, true)", (str(doer2_id),))
                owner_conn.execute(
                    "INSERT INTO interventions.episodes "
                    "(id, doer_id, app_package, local_date, last_revision, highest_stage) "
                    "VALUES (%s, %s, 'com.example.video', %s, 4, 4), "
                    "(%s, %s, 'com.example.games', %s, 4, 4)",
                    (ep2_id, doer2_id, t0.date(), ep2_games_id, doer2_id, t0.date()),
                )

            app = create_app()
            async with (
                app.router.lifespan_context(app),
                AsyncClient(transport=ASGITransport(app=app), base_url="http://localhost") as cli,
            ):
                # 1. Verify release route exclusion on public app
                openapi_paths = set(app.openapi().get("paths", {}).keys())
                assert "/v1/contracts/{contract_id}/timeouts" not in openapi_paths
                assert "/v1/me/timeouts" not in openapi_paths
                assert "/v1/timeouts/{lease_id}/override" not in openapi_paths
                assert "/v1/timeouts/{timeout_id}/cancel" not in openapi_paths
                r_pub = await cli.get("/v1/me/timeouts")
                assert r_pub.status_code in (400, 401, 404)
                r_pub_post = await cli.post(f"/v1/contracts/{contract_id}/timeouts", json={})
                r_pub_ov = await cli.post(f"/v1/timeouts/{uuid4()}/override")
                r_pub_cancel = await cli.post(f"/v1/timeouts/{uuid4()}/cancel")
                assert r_pub_post.status_code in (400, 401, 404)
                assert r_pub_ov.status_code in (400, 401, 404)
                assert r_pub_cancel.status_code in (400, 401, 404)

                db: Database = app.state.database
                try:
                    await _run_db_checks(db, helper_id, doer_id, contract_id, ep_id, t0)
                    await _run_concurrency_restart_revocation_checks(
                        db=db,
                        db_port=db_port,
                        secret=secret,
                        helper_id=helper2_id,
                        doer_id=doer2_id,
                        contract_id=contract2_id,
                        ep_video_id=ep2_id,
                        ep_games_id=ep2_games_id,
                        t0=t0,
                    )
                except Exception:
                    import traceback

                    traceback.print_exc()
                    raise


async def _run_db_checks(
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
        # 2. Forbidden target rejected (403)
        async with scoped(db, helper_actor, "timeouts.create", contract_id) as session:
            with pytest.raises(HTTPException) as exc_forb:
                await create_timeout_lease(
                    session,
                    helper_id=helper_id,
                    contract_id=contract_id,
                    payload=TimeoutCreateIn(
                        app_ref="com.android.settings",
                        duration_seconds=300,
                        episode_id=ep_id,
                        version=1,
                    ),
                    now=t0,
                )
            assert exc_forb.value.status_code == 403

        # 3. Create lease + idempotent activation_id replay
        aid1 = uuid4()
        async with scoped(db, helper_actor, "timeouts.create", contract_id) as session:
            lease1 = await create_timeout_lease(
                session,
                helper_id=helper_id,
                contract_id=contract_id,
                payload=TimeoutCreateIn(
                    app_ref="com.example.video",
                    duration_seconds=300,
                    episode_id=ep_id,
                    version=1,
                    activation_id=aid1,
                ),
                now=t0,
            )
            assert lease1.status == "active"
            assert lease1.remaining_daily_timeouts == 1

        async with scoped(db, helper_actor, "timeouts.create", contract_id) as session:
            lease1_dup = await create_timeout_lease(
                session,
                helper_id=helper_id,
                contract_id=contract_id,
                payload=TimeoutCreateIn(
                    app_ref="com.example.video",
                    duration_seconds=300,
                    episode_id=ep_id,
                    version=1,
                    activation_id=aid1,
                ),
                now=t0 + timedelta(seconds=5),
            )
            assert lease1_dup.lease_id == lease1.lease_id

        # 4. Overlapping active lease rejected (409)
        async with scoped(db, helper_actor, "timeouts.create", contract_id) as session:
            with pytest.raises(HTTPException) as exc_ov:
                await create_timeout_lease(
                    session,
                    helper_id=helper_id,
                    contract_id=contract_id,
                    payload=TimeoutCreateIn(
                        app_ref="com.example.video",
                        duration_seconds=300,
                        episode_id=ep_id,
                        version=1,
                    ),
                    now=t0 + timedelta(seconds=10),
                )
            assert exc_ov.value.status_code == 409

        # 5. Override ends lease immediately; 2nd lease succeeds, 3rd hits 2/day cap (429)
        async with scoped(db, doer_actor, "timeouts.override", lease1.lease_id) as session:
            ov = await override_timeout_lease(
                session,
                doer_id=doer_id,
                lease_id=lease1.lease_id,
                now=t0 + timedelta(seconds=20),
            )
            assert ov.status == "overridden"

        async with scoped(db, helper_actor, "timeouts.create", contract_id) as session:
            lease2 = await create_timeout_lease(
                session,
                helper_id=helper_id,
                contract_id=contract_id,
                payload=TimeoutCreateIn(
                    app_ref="com.example.video",
                    duration_seconds=120,
                    episode_id=ep_id,
                    version=1,
                ),
                now=t0 + timedelta(seconds=30),
            )
            assert lease2.remaining_daily_timeouts == 0

        # Expire lease2 by advancing time past 120s -> 3rd attempt hits 429 daily cap
        async with scoped(db, helper_actor, "timeouts.create", contract_id) as session:
            with pytest.raises(HTTPException) as exc_cap:
                await create_timeout_lease(
                    session,
                    helper_id=helper_id,
                    contract_id=contract_id,
                    payload=TimeoutCreateIn(
                        app_ref="com.example.video",
                        duration_seconds=120,
                        episode_id=ep_id,
                        version=1,
                    ),
                    now=t0 + timedelta(minutes=10),
                )
            assert exc_cap.value.status_code == 429

        async with scoped(db, doer_actor, "timeouts.list", doer_id) as session:
            lst = await list_my_timeouts(session, actor_id=doer_id, now=t0)
            assert len(lst.leases) == 2
            assert lst.remaining_daily_timeouts == 0


async def _run_concurrency_restart_revocation_checks(
    *,
    db: Database,
    db_port: int,
    secret: str,
    helper_id: object,
    doer_id: object,
    contract_id: object,
    ep_video_id: object,
    ep_games_id: object,
    t0: datetime,
) -> None:
    from uuid import UUID

    from sqlalchemy import text

    from app.core.outbox.events import Event

    assert isinstance(helper_id, UUID) and isinstance(doer_id, UUID)
    assert isinstance(contract_id, UUID)
    assert isinstance(ep_video_id, UUID) and isinstance(ep_games_id, UUID)
    helper_actor = Actor(subject=helper_id)
    doer_actor = Actor(subject=doer_id)

    # 6. Parallel activation race: 4 concurrent requests -> 1 active lease, 3 x 409
    async def _try_activate() -> TimeoutLeaseOut:
        async with scoped(db, helper_actor, "timeouts.create", contract_id) as session:
            return await create_timeout_lease(
                session,
                helper_id=helper_id,
                contract_id=contract_id,
                payload=TimeoutCreateIn(
                    app_ref="com.example.video",
                    duration_seconds=300,
                    episode_id=ep_video_id,
                    version=1,
                    activation_id=uuid4(),
                ),
                now=t0,
            )

    results = await asyncio.gather(*(_try_activate() for _ in range(4)), return_exceptions=True)
    winners = [r for r in results if isinstance(r, TimeoutLeaseOut)]
    errors = [r for r in results if isinstance(r, HTTPException)]
    assert len(winners) == 1
    assert len(errors) == 3
    assert all(e.status_code == 409 for e in errors)
    lease_p = winners[0]
    assert lease_p.status == "active"
    assert lease_p.remaining_daily_timeouts == 1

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
        active_cnt = owner_conn.execute(
            "SELECT count(*) FROM timeouts.timeout_leases WHERE doer_id = %s AND status = 'active'",
            (doer_id,),
        ).fetchone()
        cnt_row = owner_conn.execute(
            "SELECT count FROM support.daily_counters "
            "WHERE party_id = %s AND kind = 'timeout_received' AND local_date = %s",
            (doer_id, t0.date()),
        ).fetchone()
        assert active_cnt == (1,)
        assert cnt_row == (1,)

    # 7. Simulated restart: new app & fresh DB pool preserve active lease and exclude routes
    restarted_app = create_app()
    worker_db = Database("worker")
    try:
        async with restarted_app.router.lifespan_context(restarted_app):
            restarted_paths = set(restarted_app.openapi().get("paths", {}).keys())
            assert "/v1/contracts/{contract_id}/timeouts" not in restarted_paths
            assert "/v1/me/timeouts" not in restarted_paths
            assert "/v1/timeouts/{lease_id}/override" not in restarted_paths
            assert "/v1/timeouts/{timeout_id}/cancel" not in restarted_paths
            restarted_db: Database = restarted_app.state.database
            async with scoped(restarted_db, doer_actor, "timeouts.list", doer_id) as session:
                after_restart = await list_my_timeouts(session, actor_id=doer_id, now=t0)
                assert len(after_restart.leases) == 1
                assert after_restart.leases[0].lease_id == lease_p.lease_id
                assert after_restart.leases[0].status == "active"
                assert after_restart.leases[0].expires_at == lease_p.expires_at
                assert after_restart.remaining_daily_timeouts == 1

            # Expiry worker transitions elapsed lease to expired after restart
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
                owner_conn.execute(
                    "UPDATE timeouts.timeout_leases "
                    "SET started_at = clock_timestamp() - interval '5 minutes', "
                    "expires_at = clock_timestamp() - interval '1 minute' "
                    "WHERE id = %s",
                    (lease_p.lease_id,),
                )
            async with worker_db.transaction() as wsession:
                await wsession.execute(
                    text("SELECT set_config('rise.scope', 'worker:timeouts', true)")
                )
                await timeout_expiry_effect(
                    wsession,
                    Event(
                        event_id=uuid4(),
                        stream=contract_id,
                        seq=1,
                        version=1,
                        kind="timeouts.lease.activated",
                        resource_id=lease_p.lease_id,
                        occurred_at=t0,
                    ),
                )
            async with scoped(restarted_db, doer_actor, "timeouts.list", doer_id) as session:
                after_expiry = await list_my_timeouts(session, actor_id=doer_id, now=t0)
                assert after_expiry.leases[0].status == "expired"

            # 8. Revocation blocks new activations (scope disabled -> 403; contract revoked -> 409)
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
                    (contract_id,),
                )

            async with scoped(
                restarted_db, helper_actor, "timeouts.create", contract_id
            ) as session:
                with pytest.raises(HTTPException) as exc_scope_rev:
                    await create_timeout_lease(
                        session,
                        helper_id=helper_id,
                        contract_id=contract_id,
                        payload=TimeoutCreateIn(
                            app_ref="com.example.games",
                            duration_seconds=120,
                            episode_id=ep_games_id,
                            version=1,
                        ),
                        now=t0 + timedelta(minutes=1),
                    )
                assert exc_scope_rev.value.status_code == 403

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
                    (contract_id,),
                )

            async with scoped(
                restarted_db, helper_actor, "timeouts.create", contract_id
            ) as session:
                with pytest.raises(HTTPException) as exc_ct_rev:
                    await create_timeout_lease(
                        session,
                        helper_id=helper_id,
                        contract_id=contract_id,
                        payload=TimeoutCreateIn(
                            app_ref="com.example.games",
                            duration_seconds=120,
                            episode_id=ep_games_id,
                            version=1,
                        ),
                        now=t0 + timedelta(minutes=2),
                    )
                assert exc_ct_rev.value.status_code == 409
    finally:
        await worker_db.engine.dispose()
