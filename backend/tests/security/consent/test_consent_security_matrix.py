"""S43 security matrix: scopes x recipient x revocation point + release route exclusion."""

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
from sqlalchemy import text
from testcontainers.core.container import DockerContainer

from app.core.authorization.consent import evaluate_grant
from app.core.db.runtime import Database
from app.core.security.context import Actor, scoped
from app.domains.timeouts.queue.service import enqueue_or_activate_timeout, promote_next_timeout
from app.domains.timeouts.wire import TimeoutCreateIn
from app.domains.usage.service import (
    enroll_test_source,
    get_contract_usage_projection,
    upsert_usage_day,
)
from app.domains.usage.wire import AllowedAppDetailIn, UsageDayPutIn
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


def test_consent_security_matrix_and_release_audit(monkeypatch: pytest.MonkeyPatch) -> None:
    with asyncio.Runner(loop_factory=asyncio.SelectorEventLoop) as runner:
        runner.run(_exercise_matrix(monkeypatch))


async def _exercise_matrix(monkeypatch: pytest.MonkeyPatch) -> None:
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
    monkeypatch.setenv("JWT_PUBLIC_KEYS", json.dumps({"test-s43": pub_pem}))
    monkeypatch.setenv("JWT_ACTIVE_KID", "test-s43")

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
            outsider_id = uuid4()
            circle_id = uuid4()
            contract_id = uuid4()
            ep_id = uuid4()
            t0 = datetime(2026, 12, 14, 12, 0, tzinfo=UTC)
            yesterday = (t0 - timedelta(days=1)).date()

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
                for pid in (doer_id, helper_id, outsider_id):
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
                    "VALUES (%s, 'Sec Matrix Circle', 'sec matrix circle', 8, %s, 'h')",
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
                    "VALUES (%s, 1, 'named_app', true), (%s, 1, 'timeout', true)",
                    (contract_id, contract_id),
                )
                owner_conn.execute(
                    "INSERT INTO consent.hidden_apps (owner_id, package_name) "
                    "VALUES (%s, 'com.hidden.wallet')",
                    (doer_id,),
                )
                owner_conn.execute("SELECT set_config('rise.actor', %s, true)", (str(doer_id),))
                owner_conn.execute(
                    "INSERT INTO interventions.episodes "
                    "(id, doer_id, app_package, local_date, last_revision, highest_stage) "
                    "VALUES (%s, %s, 'com.example.video', %s, 4, 4)",
                    (ep_id, doer_id, t0.date()),
                )

            app = create_app()
            # 1. Release OpenAPI must exclude isolated usage & timeout routes
            paths = set(app.openapi().get("paths", {}).keys())
            assert "/v1/me/usage-days/{local_date}" not in paths
            assert "/v1/contracts/{contract_id}/usage" not in paths
            assert "/v1/contracts/{contract_id}/timeouts" not in paths
            assert "/v1/me/timeouts" not in paths

            # 2. Android manifest audit: no QUERY_ALL_PACKAGES, allowBackup=false preserved
            manifest = (ROOT / "android/app/src/main/AndroidManifest.xml").read_text()
            assert "QUERY_ALL_PACKAGES" not in manifest
            assert 'android:allowBackup="false"' in manifest

            async with app.router.lifespan_context(app):
                db: Database = app.state.database
                doer_actor = Actor(subject=doer_id)
                helper_actor = Actor(subject=helper_id)
                outsider_actor = Actor(subject=outsider_id)

                # 3. Ingest synthetic usage with hidden app, verify RLS hides it from helper
                async with scoped(db, doer_actor, "usage.write", doer_id) as session:
                    await enroll_test_source(
                        session, owner_id=doer_id, device_generation="s43-gen", now=t0
                    )
                    await upsert_usage_day(
                        session,
                        owner_id=doer_id,
                        local_date=yesterday,
                        payload=UsageDayPutIn(
                            generation="s43-gen",
                            revision=1,
                            observed_seconds=1200,
                            coverage="COMPLETE",
                            as_of=t0 - timedelta(minutes=5),
                            allowed_details=[
                                AllowedAppDetailIn(
                                    app_package="com.example.video", observed_seconds=700
                                ),
                                AllowedAppDetailIn(
                                    app_package="com.hidden.wallet", observed_seconds=500
                                ),
                            ],
                        ),
                        now=t0,
                    )

                async with scoped(db, helper_actor, "usage.read", contract_id) as session:
                    proj = await get_contract_usage_projection(
                        session,
                        actor_id=helper_id,
                        contract_id=contract_id,
                        local_date=yesterday,
                        now=t0,
                    )
                    assert [a.app_package for a in proj.apps] == ["com.example.video"]
                    rls_pkgs = (
                        (await session.execute(text("SELECT app_package FROM usage.app_usage")))
                        .scalars()
                        .all()
                    )
                    assert list(rls_pkgs) == ["com.example.video"]

                # 4. Activate lease + enqueue waiting item, then REVOKE contract while queued
                async with scoped(db, helper_actor, "timeouts.create", contract_id) as session:
                    await enqueue_or_activate_timeout(
                        session,
                        helper_id=helper_id,
                        contract_id=contract_id,
                        payload=TimeoutCreateIn(
                            app_ref="com.example.video",
                            duration_seconds=60,
                            episode_id=ep_id,
                            version=1,
                        ),
                        now=t0,
                    )
                    await enqueue_or_activate_timeout(
                        session,
                        helper_id=helper_id,
                        contract_id=contract_id,
                        payload=TimeoutCreateIn(
                            app_ref="com.example.video",
                            duration_seconds=60,
                            episode_id=ep_id,
                            version=1,
                        ),
                        now=t0 + timedelta(seconds=5),
                    )

                # Revoke contract while queued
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

                # Promotion must deny queued entry and NOT debit daily timeout quota
                async with scoped(db, doer_actor, "timeouts.promote", doer_id) as session:
                    promoted = await promote_next_timeout(
                        session,
                        doer_id=doer_id,
                        app_package="com.example.video",
                        now=t0 + timedelta(seconds=70),
                    )
                    assert promoted is None

                # Outsider & helper both denied by evaluate_grant across all scopes
                async with scoped(db, outsider_actor, "consent.check", outsider_id) as session:
                    for sc in ("total", "named_app", "nudge", "partner_alert", "timeout"):
                        assert not await evaluate_grant(
                            session,
                            circle_id=circle_id,
                            doer_id=doer_id,
                            helper_id=helper_id,
                            scope=sc,
                        )
                        assert not await evaluate_grant(
                            session,
                            circle_id=circle_id,
                            doer_id=doer_id,
                            helper_id=outsider_id,
                            scope=sc,
                        )

                # Helper nudge attempt after revocation denied (403/409)
                async with scoped(db, helper_actor, "timeouts.create", contract_id) as session:
                    with pytest.raises(HTTPException) as exc_rev:
                        await enqueue_or_activate_timeout(
                            session,
                            helper_id=helper_id,
                            contract_id=contract_id,
                            payload=TimeoutCreateIn(
                                app_ref="com.example.video",
                                duration_seconds=60,
                                episode_id=ep_id,
                                version=1,
                            ),
                            now=t0 + timedelta(seconds=80),
                        )
                    assert exc_rev.value.status_code in (403, 409)
