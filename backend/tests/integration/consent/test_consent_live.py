"""Live PostgreSQL + Redis + FastAPI integration tests for S32 consent contracts."""

from __future__ import annotations

import asyncio
import json
import secrets
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import UUID, uuid4

import psycopg
import pytest
from alembic import command
from alembic.config import Config
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from httpx import ASGITransport, AsyncClient
from psycopg import sql
from testcontainers.core.container import DockerContainer

from app.core.authorization.consent import evaluate_grant
from app.core.db.runtime import Database
from app.core.outbox.events import Event
from app.core.security.jwt import JwtKeySet
from app.jobs.revocation.processor import consent_revocation_effect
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
        .public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)
        .decode()
    )
    return priv, pub


def test_consent_contracts_and_revocation_live(monkeypatch: pytest.MonkeyPatch) -> None:
    with asyncio.Runner(loop_factory=asyncio.SelectorEventLoop) as runner:
        runner.run(_exercise_consent(monkeypatch))


async def _exercise_consent(monkeypatch: pytest.MonkeyPatch) -> None:
    secret = secrets.token_hex(32)
    redis_secret = secrets.token_hex(32)
    app_secret = secrets.token_hex(32)
    priv, pub = _rsa_pem_pair()
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("APP_SECRET", app_secret)
    monkeypatch.setenv("DB_HOST", "127.0.0.1")
    monkeypatch.setenv("REDIS_HOST", "127.0.0.1")
    monkeypatch.setenv("REDIS_PASSWORD", redis_secret)
    monkeypatch.setenv("LIMIT_HMAC_KEY", secrets.token_hex(32))
    monkeypatch.setenv("OTP_HMAC_KEY", secrets.token_hex(32))
    monkeypatch.setenv("REFRESH_HMAC_KEY", secrets.token_hex(32))
    monkeypatch.setenv("SAFETY_LIMIT_PER_MINUTE", "120")
    monkeypatch.setenv("JWT_ISSUER", "risecircle-test")
    monkeypatch.setenv("JWT_AUDIENCE", "risecircle-api")
    monkeypatch.setenv("JWT_PRIVATE_KEY", priv)
    monkeypatch.setenv("JWT_PUBLIC_KEYS", json.dumps({"s32-kid": pub}))
    monkeypatch.setenv("JWT_ACTIVE_KID", "s32-kid")

    pg_box = (
        DockerContainer("postgres:17.6-bookworm")
        .with_exposed_ports(5432)
        .with_env("POSTGRES_PASSWORD", secret)
        .with_env("POSTGRES_DB", "rise_test")
    )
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
                    user="postgres",
                    password=secret,
                    dbname="rise_test",
                    connect_timeout=2,
                    autocommit=True,
                )
                break
            except psycopg.OperationalError:
                time.sleep(0.5)
        else:
            pytest.fail("database unavailable")

        with admin:
            admin.execute((ROOT / "ops/compose/bootstrap.sql").read_text())
            for role in ("api", "worker", "restricted_admin", "migrator"):
                pwd = secrets.token_hex(32)
                monkeypatch.setenv("DB_" + role.upper() + "_PASSWORD", pwd)
                admin.execute(
                    sql.SQL("ALTER ROLE {} PASSWORD {}").format(
                        sql.Identifier(role), sql.Literal(pwd)
                    )
                )

        cfg = Config(str(ROOT / "backend/alembic.ini"))
        cfg.set_main_option("script_location", str(ROOT / "backend/migrations"))
        command.upgrade(cfg, "s32_001")
        monkeypatch.delenv("DB_MIGRATOR_PASSWORD", raising=False)

        alice, bob = uuid4(), uuid4()
        s_alice, s_bob = uuid4(), uuid4()
        c1 = uuid4()
        keys = JwtKeySet.from_env()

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
            for pid, sid in ((alice, s_alice), (bob, s_bob)):
                owner_conn.execute(
                    "INSERT INTO identity.principals(id, kind, state, created_at, activated_at) "
                    "VALUES (%s, 'user', 'active', clock_timestamp(), clock_timestamp())",
                    (pid,),
                )
                owner_conn.execute(
                    "INSERT INTO sessions.sessions("
                    "id, principal_id, family_id, device_id, created_at, expires_at, last_seen_at"
                    ") VALUES (%s, %s, %s, 'dev', clock_timestamp(), "
                    "clock_timestamp() + interval '1 day', clock_timestamp())",
                    (sid, pid, uuid4()),
                )

            owner_conn.execute(
                "INSERT INTO circles.circles("
                "id, name_display, name_normalized, capacity, leader_id, invite_secret_hash"
                ") VALUES (%s, 'Consent Circle', 'consent circle', 8, %s, 'h1')",
                (c1, alice),
            )
            owner_conn.execute(
                "INSERT INTO circles.membership_periods("
                "id, circle_id, principal_id, role, joined_at"
                ") VALUES (%s, %s, %s, 'leader', clock_timestamp() - interval '1 hour')",
                (uuid4(), c1, alice),
            )
            owner_conn.execute(
                "INSERT INTO circles.membership_periods("
                "id, circle_id, principal_id, role, joined_at"
                ") VALUES (%s, %s, %s, 'member', clock_timestamp() - interval '1 hour')",
                (uuid4(), c1, bob),
            )

        h_alice = {"Authorization": f"Bearer {keys.issue_access(alice, s_alice)[0]}"}
        h_bob = {"Authorization": f"Bearer {keys.issue_access(bob, s_bob)[0]}"}

        app = create_app()
        worker_db = Database("worker")
        try:
            async with (
                app.router.lifespan_context(app),
                AsyncClient(transport=ASGITransport(app=app), base_url="http://localhost") as cli,
            ):
                exp_ok = (datetime.now(UTC) + timedelta(days=7)).isoformat()
                exp_bad = (datetime.now(UTC) + timedelta(days=45)).isoformat()

                # 1. Self-grant, missing timeout conditions, and >30d expiry rejected (422).
                assert (
                    await cli.post(
                        f"/v1/circles/{c1}/contracts",
                        headers=h_alice,
                        json={
                            "helper_id": str(alice),
                            "scopes": ["total"],
                            "expires_at": exp_ok,
                        },
                    )
                ).status_code == 422
                assert (
                    await cli.post(
                        f"/v1/circles/{c1}/contracts",
                        headers=h_alice,
                        json={
                            "helper_id": str(bob),
                            "scopes": ["timeout"],
                            "expires_at": exp_ok,
                        },
                    )
                ).status_code == 422
                assert (
                    await cli.post(
                        f"/v1/circles/{c1}/contracts",
                        headers=h_alice,
                        json={
                            "helper_id": str(bob),
                            "scopes": ["total"],
                            "expires_at": exp_bad,
                        },
                    )
                ).status_code == 422

                # 2. Offer valid contract with Instagram timeout fixture.
                offer = await cli.post(
                    f"/v1/circles/{c1}/contracts",
                    headers=h_alice,
                    json={
                        "helper_id": str(bob),
                        "scopes": ["named_app", "timeout"],
                        "conditions": {
                            "app_package": "com.instagram.android",
                            "max_minutes": 30,
                            "daily_cap": 2,
                        },
                        "expires_at": exp_ok,
                    },
                )
                assert offer.status_code == 201
                cid = offer.json()["id"]
                assert offer.json()["state"] == "pending"
                assert offer.json()["scopes"]["nudge"] is False

                # 3. Helper Bob accepts version 1.
                acc = await cli.post(
                    f"/v1/contracts/{cid}/accept",
                    headers=h_bob,
                    json={"version": 1},
                )
                assert acc.status_code == 200
                assert acc.json()["state"] == "active"

                async with worker_db.transaction() as session:
                    assert await evaluate_grant(
                        session,
                        circle_id=c1,
                        doer_id=alice,
                        helper_id=bob,
                        scope="timeout",
                        app_package="com.instagram.android",
                    )
                    assert not await evaluate_grant(
                        session,
                        circle_id=c1,
                        doer_id=alice,
                        helper_id=bob,
                        scope="nudge",
                    )

                # 4. Hidden app overrides active grant.
                hid = await cli.put(
                    "/v1/me/hidden-apps",
                    headers=h_alice,
                    json={"packages": ["com.instagram.android"]},
                )
                assert hid.status_code == 200
                async with worker_db.transaction() as session:
                    assert not await evaluate_grant(
                        session,
                        circle_id=c1,
                        doer_id=alice,
                        helper_id=bob,
                        scope="timeout",
                        app_package="com.instagram.android",
                    )

                # 5. Replace contract -> revokes old version, stale accept returns 409.
                rep = await cli.post(
                    f"/v1/contracts/{cid}/replace",
                    headers=h_alice,
                    json={
                        "version": 1,
                        "scopes": ["total"],
                        "expires_at": exp_ok,
                    },
                )
                assert rep.status_code == 200
                assert rep.json()["version"] == 2
                assert rep.json()["state"] == "pending"

                assert (
                    await cli.post(
                        f"/v1/contracts/{cid}/accept",
                        headers=h_bob,
                        json={"version": 1},
                    )
                ).status_code == 409

                assert (
                    await cli.post(
                        f"/v1/contracts/{cid}/accept",
                        headers=h_bob,
                        json={"version": 2},
                    )
                ).status_code == 200

                # 6. Membership revocation outbox effect revokes live contract.
                ev = Event(
                    event_id=uuid4(),
                    stream=c1,
                    seq=1,
                    kind="circles.membership.revoked",
                    resource_id=bob,
                    version=1,
                    occurred_at=datetime.now(UTC),
                )
                async with worker_db.transaction() as session:
                    await consent_revocation_effect(session, ev)
                    assert not await evaluate_grant(
                        session,
                        circle_id=c1,
                        doer_id=alice,
                        helper_id=bob,
                        scope="total",
                    )

                listed = await cli.get("/v1/me/contracts", headers=h_alice)
                assert listed.status_code == 200
                assert listed.json()["items"][0]["state"] == "revoked"
                _ = UUID(cid)
        finally:
            await worker_db.engine.dispose()
