"""Live S15 integration tests: /v1/me, PATCH /v1/me, scheduled zone, conflicts, RLS, catch-up."""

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
from app.domains.identity.security import otp_digest, otp_key
from app.jobs.boundaries.processor import process_due_boundaries_tick
from app.jobs.queue import claim, schedule
from app.main import create_app

ROOT = Path(__file__).resolve().parents[4]
PW = "profile-strong-pass-15!"


def test_live_profile_and_boundaries(monkeypatch: pytest.MonkeyPatch) -> None:
    with asyncio.Runner(loop_factory=asyncio.SelectorEventLoop) as runner:
        runner.run(_exercise_profile(monkeypatch))


async def _register_verify_login(
    client: AsyncClient,
    worker_db: Database,
    email: str,
    zone: str,
    name: str,
) -> dict[str, str]:
    reg = await client.post(
        "/v1/auth/register",
        headers={"idempotency-key": str(uuid4())},
        json={
            "email": email,
            "password": PW,
            "display_name": name,
            "zone": zone,
            "terms_version": "2026-12-01",
            "adult_confirmed": True,
        },
    )
    assert reg.status_code == 202
    assert await schedule(worker_db) >= 1
    item = await claim(worker_db)
    assert item is not None
    code = "654321"
    digest = otp_digest(otp_key(), "register_verify", item.event.stream, item.event.version, code)
    async with worker_db.transaction() as session:
        await session.execute(
            text(
                "SELECT identity.stamp_otp_digest("
                ":p_principal, 'register_verify', :p_gen, :p_digest)"
            ),
            {"p_principal": item.event.stream, "p_gen": item.event.version, "p_digest": digest},
        )
    assert (
        await client.post("/v1/auth/verify", json={"email": email, "code": code})
    ).status_code == 204
    login = await client.post("/v1/auth/login", json={"email": email, "password": PW})
    assert login.status_code == 200
    return dict(login.json())


async def _exercise_profile(monkeypatch: pytest.MonkeyPatch) -> None:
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

    pg_box = (
        DockerContainer("postgres:17.6-bookworm")
        .with_exposed_ports(5432)
        .with_env("POSTGRES_PASSWORD", pg_secret)
        .with_env("POSTGRES_DB", "rise_test")
    )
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
            command.upgrade(cfg, "s15_001")
            monkeypatch.delenv("DB_MIGRATOR_PASSWORD")

            app = create_app()
            worker_db = Database("worker")
            try:
                async with (
                    app.router.lifespan_context(app),
                    AsyncClient(
                        transport=ASGITransport(app=app),
                        base_url="http://localhost",
                        headers={"host": "localhost"},
                    ) as client,
                ):
                    tok_a = await _register_verify_login(
                        client, worker_db, "alice.time@example.com", "Asia/Kolkata", "Alice"
                    )
                    tok_b = await _register_verify_login(
                        client, worker_db, "bob.time@example.com", "America/New_York", "Bob"
                    )
                    auth_a = {"authorization": f"Bearer {tok_a['access_token']}"}
                    auth_b = {"authorization": f"Bearer {tok_b['access_token']}"}

                    me_a = (await client.get("/v1/me", headers=auth_a)).json()
                    assert me_a["zone"] == "Asia/Kolkata"
                    assert me_a["version"] == 1
                    assert me_a["pending_zone"] is None
                    assert "local_date" in me_a and "server_time" in me_a

                    # Invalid IANA zone rejected 422.
                    assert (
                        await client.patch(
                            "/v1/me",
                            headers={**auth_a, "idempotency-key": str(uuid4())},
                            json={"zone": "Mars/Olympus", "version": 1},
                        )
                    ).status_code == 422

                    # Missing Idempotency-Key rejected 422.
                    assert (
                        await client.patch(
                            "/v1/me",
                            headers=auth_a,
                            json={"display_name": "Alice K", "version": 1},
                        )
                    ).status_code == 422

                    # Patch display_name + schedule zone change -> 200, version=2, snapshot stored.
                    patch1 = await client.patch(
                        "/v1/me",
                        headers={**auth_a, "idempotency-key": str(uuid4())},
                        json={
                            "display_name": "Alice K",
                            "zone": "America/New_York",
                            "version": 1,
                        },
                    )
                    assert patch1.status_code == 200
                    body1 = patch1.json()
                    assert body1["profile"]["display_name"] == "Alice K"
                    assert body1["profile"]["zone"] == "Asia/Kolkata"
                    assert body1["profile"]["pending_zone"] == "America/New_York"
                    assert body1["profile"]["version"] == 2

                    # Stale offline edit conflict (version=1) -> 409.
                    assert (
                        await client.patch(
                            "/v1/me",
                            headers={**auth_a, "idempotency-key": str(uuid4())},
                            json={"display_name": "Stale", "version": 1},
                        )
                    ).status_code == 409

                    # Second pending zone change denied (at most one pending change -> 409).
                    assert (
                        await client.patch(
                            "/v1/me",
                            headers={**auth_a, "idempotency-key": str(uuid4())},
                            json={"zone": "Pacific/Apia", "version": 2},
                        )
                    ).status_code == 409

                    # Week zone snapshot persisted.
                    assert admin.execute(
                        "SELECT count(*) FROM profile.week_zone_snapshots WHERE principal_id = %s",
                        (UUID(me_a["id"]),),
                    ).fetchone() == (1,)

                    # Due boundary catch-up + repeated execution idempotency.
                    admin.execute(
                        "UPDATE profile.day_boundaries "
                        "SET next_due_at = now() - interval '1 minute' "
                        "WHERE principal_id = %s",
                        (UUID(me_a["id"]),),
                    )
                    assert await process_due_boundaries_tick(worker_db) >= 1
                    assert await process_due_boundaries_tick(worker_db) == 0

                    # Cross-account RLS: Bob cannot read Alice's zone_periods via api role.
                    me_b = (await client.get("/v1/me", headers=auth_b)).json()
                    api_db = Database("api")
                    try:
                        async with api_db.transaction() as session:
                            await session.execute(
                                text("SELECT set_config('rise.actor', :actor, true)"),
                                {"actor": me_b["id"]},
                            )
                            leaked = (
                                await session.execute(
                                    text(
                                        "SELECT id FROM profile.zone_periods "
                                        "WHERE principal_id = :p"
                                    ),
                                    {"p": UUID(me_a["id"])},
                                )
                            ).fetchall()
                            assert leaked == []
                    finally:
                        await api_db.engine.dispose()
            finally:
                await worker_db.engine.dispose()
