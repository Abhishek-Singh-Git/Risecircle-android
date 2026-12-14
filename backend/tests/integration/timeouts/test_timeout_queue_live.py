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
from app.domains.timeouts.wire import TimeoutCreateIn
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
