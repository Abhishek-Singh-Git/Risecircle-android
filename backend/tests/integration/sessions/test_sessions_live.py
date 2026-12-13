"""Live S11 integration tests: login throttling, concurrent refresh, reuse, logout, RLS."""

from __future__ import annotations

import asyncio
import secrets
import time
from pathlib import Path
from uuid import UUID, uuid4

import psycopg
import pytest
from alembic import command
from alembic.config import Config
from httpx import ASGITransport, AsyncClient
from psycopg import sql
from sqlalchemy import text
from testcontainers.core.container import DockerContainer

from app.core.db.runtime import Database
from app.domains.sessions.events import (
    register_invalidation_handler,
    unregister_invalidation_handler,
)
from app.jobs.queue import claim, dispatch, schedule
from app.jobs.registry import installed
from app.main import create_app

ROOT = Path(__file__).resolve().parents[4]
PW_ALICE = "alice-strong-pass-15!"
PW_BOB = "bob-strong-pass-15!!"


def test_live_sessions(monkeypatch: pytest.MonkeyPatch) -> None:
    with asyncio.Runner(loop_factory=asyncio.SelectorEventLoop) as runner:
        runner.run(_exercise_live_sessions(monkeypatch))


async def _register_and_verify(
    client: AsyncClient,
    worker_db: Database,
    email: str,
    password: str,
    name: str,
) -> str:
    reg = await client.post(
        "/v1/auth/register",
        headers={"idempotency-key": str(uuid4())},
        json={
            "email": email,
            "password": password,
            "display_name": name,
            "zone": "UTC",
            "terms_version": "2026-12-01",
            "adult_confirmed": True,
        },
    )
    assert reg.status_code == 202
    assert await schedule(worker_db) >= 1
    item = await claim(worker_db)
    assert item is not None
    # Stamp known code instead of reading Mailpit here; S10 tests Mailpit delivery.
    from app.domains.identity.security import otp_digest, otp_key

    code = "123456"
    digest = otp_digest(otp_key(), "register_verify", item.event.stream, item.event.version, code)
    async with worker_db.transaction() as session:
        await session.execute(
            text(
                "SELECT identity.stamp_otp_digest("
                ":p_principal, 'register_verify', :p_gen, :p_digest)"
            ),
            {"p_principal": item.event.stream, "p_gen": item.event.version, "p_digest": digest},
        )
    # Mark receipt done directly by completing effect without SMTP.
    ver = await client.post("/v1/auth/verify", json={"email": email, "code": code})
    assert ver.status_code == 204
    return email


async def _exercise_live_sessions(monkeypatch: pytest.MonkeyPatch) -> None:
    pg_secret = secrets.token_hex(32)
    redis_secret = secrets.token_hex(32)
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("DB_HOST", "127.0.0.1")
    monkeypatch.setenv("REDIS_HOST", "127.0.0.1")
    monkeypatch.setenv("REDIS_PASSWORD", redis_secret)
    monkeypatch.setenv("LIMIT_HMAC_KEY", secrets.token_hex(32))
    monkeypatch.setenv("OTP_HMAC_KEY", secrets.token_hex(32))
    monkeypatch.setenv("REFRESH_HMAC_KEY", secrets.token_hex(32))
    monkeypatch.setenv("SAFETY_LIMIT_PER_MINUTE", "120")

    pg_box = DockerContainer("postgres:17.6-bookworm").with_exposed_ports(5432)
    pg_box.with_env("POSTGRES_PASSWORD", pg_secret).with_env("POSTGRES_DB", "rise_test")
    redis_box = (
        DockerContainer("redis:7.4.12-bookworm")
        .with_exposed_ports(6379)
        .with_command(f"redis-server --requirepass {redis_secret}")
    )

    with pg_box, redis_box:
        pg_port = int(pg_box.get_exposed_port(5432))
        redis_port = int(redis_box.get_exposed_port(6379))
        monkeypatch.setenv("DB_PORT", str(pg_port))
        monkeypatch.setenv("REDIS_PORT", str(redis_port))

        for _ in range(60):
            try:
                admin = psycopg.connect(
                    host="127.0.0.1",
                    port=pg_port,
                    user="postgres",
                    password=pg_secret,
                    dbname="rise_test",
                    connect_timeout=2,
                    autocommit=True,
                )
                break
            except psycopg.OperationalError:
                time.sleep(0.5)
        else:
            pytest.fail("postgres unavailable")

        with admin:
            admin.execute((ROOT / "ops/compose/bootstrap.sql").read_text())
            for role in ("api", "worker", "restricted_admin", "migrator"):
                pw = secrets.token_hex(32)
                monkeypatch.setenv("DB_" + role.upper() + "_PASSWORD", pw)
                admin.execute(
                    sql.SQL("ALTER ROLE {} PASSWORD {}").format(
                        sql.Identifier(role), sql.Literal(pw)
                    )
                )
            cfg = Config(str(ROOT / "backend/alembic.ini"))
            cfg.set_main_option("script_location", str(ROOT / "backend/migrations"))
            command.upgrade(cfg, "s11_001")
            monkeypatch.delenv("DB_MIGRATOR_PASSWORD")

            app = create_app()
            worker_db = Database("worker")
            invalidations: list[tuple[UUID, UUID, str]] = []

            async def _on_invalidation(principal_id: UUID, session_id: UUID, reason: str) -> None:
                invalidations.append((principal_id, session_id, reason))

            register_invalidation_handler("test-channel", _on_invalidation)
            try:
                async with (
                    app.router.lifespan_context(app),
                    AsyncClient(
                        transport=ASGITransport(app=app),
                        base_url="http://localhost",
                        headers={"host": "localhost"},
                    ) as client,
                ):
                    await _register_and_verify(
                        client, worker_db, "alice@example.com", PW_ALICE, "Alice"
                    )
                    await _register_and_verify(client, worker_db, "bob@example.com", PW_BOB, "Bob")

                    # Pending Carol cannot log in.
                    carol_reg = await client.post(
                        "/v1/auth/register",
                        headers={"idempotency-key": str(uuid4())},
                        json={
                            "email": "carol@example.com",
                            "password": PW_ALICE,
                            "display_name": "Carol",
                            "zone": "UTC",
                            "terms_version": "2026-12-01",
                            "adult_confirmed": True,
                        },
                    )
                    assert carol_reg.status_code == 202
                    assert (
                        await client.post(
                            "/v1/auth/login",
                            json={"email": "carol@example.com", "password": PW_ALICE},
                        )
                    ).status_code == 401

                    # Alice logs in and reads /v1/me.
                    login_a = await client.post(
                        "/v1/auth/login",
                        json={
                            "email": "ALICE@example.com",
                            "password": PW_ALICE,
                            "device_id": "pixel-8",
                        },
                    )
                    assert login_a.status_code == 200
                    tokens_a = login_a.json()
                    assert tokens_a["expires_in"] == 600

                    me_a = await client.get(
                        "/v1/me",
                        headers={"authorization": f"Bearer {tokens_a['access_token']}"},
                    )
                    assert me_a.status_code == 200
                    assert me_a.json()["email"] == "alice@example.com"
                    assert me_a.json()["display_name"] == "Alice"
                    assert me_a.json()["state"] == "active"

                    # Query token is rejected.
                    assert (
                        await client.get(f"/v1/me?access_token={tokens_a['access_token']}")
                    ).status_code == 401

                    # Bob login failure throttling: 5 failures -> 429 Retry-After.
                    for i in range(4):
                        fail = await client.post(
                            "/v1/auth/login",
                            json={"email": "bob@example.com", "password": "wrong-password-15!"},
                        )
                        assert fail.status_code == 401, i
                    locked = await client.post(
                        "/v1/auth/login",
                        json={"email": "bob@example.com", "password": "wrong-password-15!"},
                    )
                    assert locked.status_code == 429
                    assert int(locked.headers["retry-after"]) >= 1
                    # Even right password is locked during cooldown.
                    assert (
                        await client.post(
                            "/v1/auth/login",
                            json={"email": "bob@example.com", "password": PW_BOB},
                        )
                    ).status_code == 429

                    # Concurrent parallel refresh: exactly one wins;
                    # reuse revokes family + successor.
                    r1, r2 = await asyncio.gather(
                        client.post(
                            "/v1/auth/refresh",
                            json={"refresh_token": tokens_a["refresh_token"]},
                        ),
                        client.post(
                            "/v1/auth/refresh",
                            json={"refresh_token": tokens_a["refresh_token"]},
                        ),
                    )
                    statuses = sorted((r1.status_code, r2.status_code))
                    assert statuses == [200, 401]
                    winner = r1.json() if r1.status_code == 200 else r2.json()

                    # Winner's successor refresh token AND old access token fail immediately.
                    assert (
                        await client.post(
                            "/v1/auth/refresh",
                            json={"refresh_token": winner["refresh_token"]},
                        )
                    ).status_code == 401
                    assert (
                        await client.get(
                            "/v1/me",
                            headers={"authorization": f"Bearer {tokens_a['access_token']}"},
                        )
                    ).status_code == 401

                    # Clean rotation, then stolen old token invalidates successor & session.
                    login_a2 = await client.post(
                        "/v1/auth/login",
                        json={
                            "email": "alice@example.com",
                            "password": PW_ALICE,
                            "device_id": "d2",
                        },
                    )
                    assert login_a2.status_code == 200
                    t_orig = login_a2.json()
                    rot = await client.post(
                        "/v1/auth/refresh",
                        json={"refresh_token": t_orig["refresh_token"]},
                    )
                    assert rot.status_code == 200
                    t_next = rot.json()
                    # Stolen old token replayed -> 401 & revokes t_next.
                    assert (
                        await client.post(
                            "/v1/auth/refresh",
                            json={"refresh_token": t_orig["refresh_token"]},
                        )
                    ).status_code == 401
                    assert (
                        await client.post(
                            "/v1/auth/refresh",
                            json={"refresh_token": t_next["refresh_token"]},
                        )
                    ).status_code == 401
                    assert (
                        await client.get(
                            "/v1/me",
                            headers={"authorization": f"Bearer {t_next['access_token']}"},
                        )
                    ).status_code == 401

                    # Two sessions: logout revokes only current; logout-all revokes remaining.
                    s1 = (
                        await client.post(
                            "/v1/auth/login",
                            json={"email": "alice@example.com", "password": PW_ALICE},
                        )
                    ).json()
                    s2 = (
                        await client.post(
                            "/v1/auth/login",
                            json={"email": "alice@example.com", "password": PW_ALICE},
                        )
                    ).json()
                    assert (
                        await client.post(
                            "/v1/auth/logout",
                            headers={"authorization": f"Bearer {s1['access_token']}"},
                        )
                    ).status_code == 204
                    assert (
                        await client.get(
                            "/v1/me",
                            headers={"authorization": f"Bearer {s1['access_token']}"},
                        )
                    ).status_code == 401
                    assert (
                        await client.get(
                            "/v1/me",
                            headers={"authorization": f"Bearer {s2['access_token']}"},
                        )
                    ).status_code == 200

                    # Channel invalidation handler notified & outbox worker delivers
                    # session.invalidated.
                    assert any(sid == UUID(s1["session_id"]) for _, sid, _ in invalidations)
                    assert await schedule(worker_db) >= 1
                    handlers = installed()
                    delivered = 0
                    while job := await claim(worker_db):
                        if job.event.kind == "session.invalidated":
                            await dispatch(worker_db, job, handlers)
                            delivered += 1
                    assert delivered >= 1

                    # Cross-account RLS: Bob cannot see Alice's sessions via api role.
                    alice_id = UUID(me_a.json()["id"])
                    bob_id = UUID(str(uuid4()))
                    api_db = Database("api")
                    try:
                        async with api_db.transaction() as session:
                            await session.execute(
                                text("SELECT set_config('rise.actor', :actor, true)"),
                                {"actor": str(bob_id)},
                            )
                            rows = (
                                await session.execute(
                                    text(
                                        "SELECT id FROM sessions.sessions WHERE principal_id = :p"
                                    ),
                                    {"p": alice_id},
                                )
                            ).fetchall()
                            assert rows == []
                    finally:
                        await api_db.engine.dispose()

                    # logout-all revokes s2.
                    assert (
                        await client.post(
                            "/v1/auth/logout-all",
                            headers={"authorization": f"Bearer {s2['access_token']}"},
                        )
                    ).status_code == 204
                    assert (
                        await client.get(
                            "/v1/me",
                            headers={"authorization": f"Bearer {s2['access_token']}"},
                        )
                    ).status_code == 401

                    # Terminated account: access token and refresh token both fail 401.
                    s3 = (
                        await client.post(
                            "/v1/auth/login",
                            json={"email": "alice@example.com", "password": PW_ALICE},
                        )
                    ).json()
                    admin.execute(
                        "UPDATE identity.principals SET state = 'deleting' WHERE id = %s",
                        (alice_id,),
                    )
                    assert (
                        await client.get(
                            "/v1/me",
                            headers={"authorization": f"Bearer {s3['access_token']}"},
                        )
                    ).status_code == 401
                    assert (
                        await client.post(
                            "/v1/auth/refresh",
                            json={"refresh_token": s3["refresh_token"]},
                        )
                    ).status_code == 401

                    # Worker retention hook callable.
                    async with worker_db.transaction() as session:
                        purged = await session.scalar(
                            text("SELECT sessions.purge_expired_sessions(100)")
                        )
                        assert isinstance(purged, int)
            finally:
                unregister_invalidation_handler("test-channel")
                await worker_db.engine.dispose()
