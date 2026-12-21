"""Live PostgreSQL + Redis + FastAPI integration tests for S36 isolated usage projections."""

from __future__ import annotations

import asyncio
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
from sqlalchemy import text
from testcontainers.core.container import DockerContainer

from app.core.db.runtime import Database
from app.core.security.context import Actor, scoped
from app.core.security.jwt import JwtKeySet
from app.domains.usage.service import (
    enroll_test_source,
    get_contract_usage_projection,
    upsert_usage_day,
    withdraw_test_source,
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


def test_usage_isolated_projections_live(monkeypatch: pytest.MonkeyPatch) -> None:
    with asyncio.Runner(loop_factory=asyncio.SelectorEventLoop) as runner:
        runner.run(_exercise_usage_live(monkeypatch))


async def _exercise_usage_live(monkeypatch: pytest.MonkeyPatch) -> None:
    secret = secrets.token_hex(32)
    priv_pem, pub_pem = _rsa_pem_pair()
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("DB_HOST", "127.0.0.1")
    monkeypatch.setenv("JWT_PRIVATE_KEY_PEM", priv_pem)
    monkeypatch.setenv("JWT_PUBLIC_KEY_PEM", pub_pem)
    monkeypatch.setenv("JWT_KID", "test-s36")

    pg_box = DockerContainer("postgres:17.6-bookworm").with_exposed_ports(5432)
    pg_box.with_env("POSTGRES_PASSWORD", secret).with_env("POSTGRES_DB", "rise_test")
    redis_box = DockerContainer("redis:7.4.12-bookworm").with_exposed_ports(6379)

    with pg_box, redis_box:
        db_port = int(pg_box.get_exposed_port(5432))
        redis_port = int(redis_box.get_exposed_port(6379))
        monkeypatch.setenv("DB_PORT", str(db_port))
        monkeypatch.setenv("REDIS_URL", f"redis://127.0.0.1:{redis_port}/0")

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

            app = create_app()
            app.state.database = Database("api")
            app.state.jwt_keys = JwtKeySet.from_env()

            # 1. Verify release route exclusion on the public app (OpenAPI + fail-closed boundary)
            openapi_paths = set(app.openapi().get("paths", {}).keys())
            assert "/v1/me/usage-days/{local_date}" not in openapi_paths
            assert "/v1/contracts/{contract_id}/usage" not in openapi_paths
            async with AsyncClient(
                transport=ASGITransport(app=app), base_url="http://test"
            ) as client:
                r1 = await client.put("/v1/me/usage-days/2026-12-13", json={})
                r2 = await client.get(f"/v1/contracts/{uuid4()}/usage?local_date=2026-12-13")
                assert r1.status_code in (400, 404)
                assert r2.status_code in (400, 404)

            doer_id = uuid4()
            helper_id = uuid4()
            outsider_id = uuid4()
            circle_id = uuid4()
            contract_id = uuid4()
            ver_id = uuid4()
            now = datetime(2026, 12, 14, 10, 0, tzinfo=UTC)
            yesterday = (now - timedelta(days=1)).date()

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
                        "VALUES (%s, %s, 'UTC', '2026-12-01T00:00:00Z', '2026-W50')",
                        (uuid4(), pid),
                    )
                owner_conn.execute(
                    "INSERT INTO circles.circles("
                    "id, name_display, name_normalized, capacity, leader_id, invite_secret_hash"
                    ") VALUES (%s, 'Usage Circle', 'usage circle', 8, %s, 'h')",
                    (circle_id, doer_id),
                )
                owner_conn.execute(
                    "INSERT INTO circles.membership_periods("
                    "id, circle_id, principal_id, role, joined_at"
                    ") VALUES (%s, %s, %s, 'leader', clock_timestamp() - interval '1 hour'), "
                    "(%s, %s, %s, 'member', clock_timestamp() - interval '1 hour')",
                    (uuid4(), circle_id, doer_id, uuid4(), circle_id, helper_id),
                )
                owner_conn.execute(
                    "INSERT INTO consent.contracts "
                    "(id, circle_id, doer_id, helper_id, current_version, state, expires_at) "
                    "VALUES (%s, %s, %s, %s, 1, 'active', %s)",
                    (contract_id, circle_id, doer_id, helper_id, now + timedelta(days=7)),
                )
                owner_conn.execute(
                    "INSERT INTO consent.contract_versions "
                    "(id, contract_id, version, conditions, expires_at, state, decided_at) "
                    "VALUES (%s, %s, 1, '{}'::jsonb, %s, 'active', %s)",
                    (ver_id, contract_id, now + timedelta(days=7), now),
                )
                owner_conn.execute(
                    "INSERT INTO consent.contract_scopes (contract_id, version, scope, enabled) "
                    "VALUES (%s, 1, 'total', true), (%s, 1, 'named_app', true)",
                    (contract_id, contract_id),
                )
                owner_conn.execute(
                    "INSERT INTO consent.hidden_apps (owner_id, package_name) "
                    "VALUES (%s, 'com.secret.bank')",
                    (doer_id,),
                )

            db: Database = app.state.database
            doer_actor = Actor(subject=doer_id)
            helper_actor = Actor(subject=helper_id)
            outsider_actor = Actor(subject=outsider_id)
            try:
                # 2. Enroll test source and ingest yesterday's summary
                async with scoped(db, doer_actor, "usage.write", doer_id) as session:
                    await enroll_test_source(
                        session, owner_id=doer_id, device_generation="gen-a", now=now
                    )
                    res = await upsert_usage_day(
                        session,
                        owner_id=doer_id,
                        local_date=yesterday,
                        payload=UsageDayPutIn(
                            generation="gen-a",
                            revision=2,
                            observed_seconds=1800,
                            coverage="COMPLETE",
                            as_of=now - timedelta(minutes=5),
                            allowed_details=[
                                AllowedAppDetailIn(
                                    app_package="com.example.study", observed_seconds=1200
                                ),
                                AllowedAppDetailIn(
                                    app_package="com.secret.bank", observed_seconds=600
                                ),
                            ],
                        ),
                        now=now,
                    )
                    assert res.is_complete_for_ranking is True
                    assert res.is_self_reported is True
                    assert res.effective_coverage == "COMPLETE"

                # 3. Replay / stale revision rejected in its own transaction
                with pytest.raises(HTTPException) as exc_stale:
                    async with scoped(db, doer_actor, "usage.write", doer_id) as session:
                        await upsert_usage_day(
                            session,
                            owner_id=doer_id,
                            local_date=yesterday,
                            payload=UsageDayPutIn(
                                generation="gen-a",
                                revision=1,
                                observed_seconds=900,
                                coverage="COMPLETE",
                                as_of=now - timedelta(minutes=10),
                            ),
                            now=now,
                        )
                assert exc_stale.value.status_code == 409

                # 4. Helper projection sees only non-hidden app; hidden app absent in SQL
                async with scoped(db, helper_actor, "usage.read", contract_id) as session:
                    proj = await get_contract_usage_projection(
                        session,
                        actor_id=helper_id,
                        contract_id=contract_id,
                        local_date=yesterday,
                        now=now,
                    )
                    assert proj.state == "available"
                    assert proj.total_observed_seconds == 1800
                    assert proj.totals_include_hidden_disclosure is True
                    assert [a.app_package for a in proj.apps] == ["com.example.study"]

                    direct_pkgs = (
                        (await session.execute(text("SELECT app_package FROM usage.app_usage")))
                        .scalars()
                        .all()
                    )
                    assert list(direct_pkgs) == ["com.example.study"]

                    stale_proj = await get_contract_usage_projection(
                        session,
                        actor_id=helper_id,
                        contract_id=contract_id,
                        local_date=yesterday,
                        now=now + timedelta(minutes=45),
                    )
                    assert stale_proj.state == "stale"

                    # 4b. Explicit unavailable state: missing usage day row
                    two_days_ago = yesterday - timedelta(days=1)
                    missing_proj = await get_contract_usage_projection(
                        session,
                        actor_id=helper_id,
                        contract_id=contract_id,
                        local_date=two_days_ago,
                        now=now,
                    )
                    assert missing_proj.state == "unavailable"
                    assert missing_proj.total_observed_seconds is None
                    assert missing_proj.apps == []
                    assert missing_proj.as_of is None

                # 4c. Explicit unavailable state: UNKNOWN coverage day row
                async with scoped(db, doer_actor, "usage.write", doer_id) as session:
                    res_unk = await upsert_usage_day(
                        session,
                        owner_id=doer_id,
                        local_date=two_days_ago,
                        payload=UsageDayPutIn(
                            generation="gen-a",
                            revision=1,
                            observed_seconds=None,
                            coverage="UNKNOWN",
                            as_of=now - timedelta(minutes=5),
                        ),
                        now=now,
                    )
                    assert res_unk.effective_coverage == "UNKNOWN"
                    assert res_unk.is_complete_for_ranking is False

                async with scoped(db, helper_actor, "usage.read", contract_id) as session:
                    unk_proj = await get_contract_usage_projection(
                        session,
                        actor_id=helper_id,
                        contract_id=contract_id,
                        local_date=two_days_ago,
                        now=now,
                    )
                    assert unk_proj.state == "unavailable"
                    assert unk_proj.total_observed_seconds is None
                    assert unk_proj.apps == []

                # 5. Wrong recipient denied with 404
                async with scoped(db, outsider_actor, "usage.read", contract_id) as session:
                    with pytest.raises(HTTPException) as exc_wrong:
                        await get_contract_usage_projection(
                            session,
                            actor_id=outsider_id,
                            contract_id=contract_id,
                            local_date=yesterday,
                            now=now,
                        )
                    assert exc_wrong.value.status_code == 404

                # 6. Policy denial (block) overrides valid consent -> state == "hidden"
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
                        "INSERT INTO safety.user_blocks (id, blocker_id, blocked_id) "
                        "VALUES (%s, %s, %s)",
                        (uuid4(), doer_id, helper_id),
                    )
                async with scoped(db, helper_actor, "usage.read", contract_id) as session:
                    blocked_proj = await get_contract_usage_projection(
                        session,
                        actor_id=helper_id,
                        contract_id=contract_id,
                        local_date=yesterday,
                        now=now,
                    )
                    assert blocked_proj.state == "hidden"
                    assert blocked_proj.total_observed_seconds is None
                    assert blocked_proj.apps == []

                # 7. Source withdrawal blocks same-day rebind
                async with scoped(db, doer_actor, "usage.write", doer_id) as session:
                    await withdraw_test_source(
                        session, owner_id=doer_id, device_generation="gen-a", now=now
                    )
                    with pytest.raises(HTTPException) as exc_rebind:
                        await enroll_test_source(
                            session, owner_id=doer_id, device_generation="gen-b", now=now
                        )
                    assert exc_rebind.value.status_code == 409
            finally:
                pass
