"""S31 Checkpoint: local days (Kolkata, New York, Kathmandu), atomic logs, streaks & isolation."""

from __future__ import annotations

import asyncio
import json
import secrets
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

import psycopg
import pytest
from alembic import command
from alembic.config import Config
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from httpx import ASGITransport, AsyncClient
from psycopg import sql
from testcontainers.core.container import DockerContainer

from app.core.db.runtime import Database
from app.core.outbox.events import Event
from app.core.security.jwt import JwtKeySet
from app.jobs.streaks.processor import streak_reconcile_effect
from app.main import create_app

ROOT = Path(__file__).resolve().parents[3]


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


def test_s31_growth_checkpoint(monkeypatch: pytest.MonkeyPatch) -> None:
    with asyncio.Runner(loop_factory=asyncio.SelectorEventLoop) as runner:
        runner.run(_exercise_growth_checkpoint(monkeypatch))


async def _exercise_growth_checkpoint(monkeypatch: pytest.MonkeyPatch) -> None:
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
    monkeypatch.setenv("JWT_PUBLIC_KEYS", json.dumps({"s31-kid": pub}))
    monkeypatch.setenv("JWT_ACTIVE_KID", "s31-kid")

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
        command.upgrade(cfg, "s30_001")
        monkeypatch.delenv("DB_MIGRATOR_PASSWORD", raising=False)

        # Users across Kolkata (UTC+5:30), New York (America/New_York), Kathmandu (UTC+5:45).
        users = [
            (uuid4(), uuid4(), "Asia/Kolkata"),
            (uuid4(), uuid4(), "America/New_York"),
            (uuid4(), uuid4(), "Asia/Kathmandu"),
        ]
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
            for pid, sid, zone in users:
                owner_conn.execute(
                    "INSERT INTO identity.principals(id, kind, state, created_at, activated_at) "
                    "VALUES (%s, 'user', 'active', clock_timestamp(), clock_timestamp())",
                    (pid,),
                )
                owner_conn.execute(
                    "INSERT INTO profile.zone_periods("
                    "id, principal_id, zone, effective_from, week_key"
                    ") VALUES (%s, %s, %s, clock_timestamp(), '2026-W50')",
                    (uuid4(), pid, zone),
                )
                owner_conn.execute(
                    "INSERT INTO sessions.sessions("
                    "id, principal_id, family_id, device_id, created_at, expires_at, last_seen_at"
                    ") VALUES (%s, %s, %s, 'dev', clock_timestamp(), "
                    "clock_timestamp() + interval '1 day', clock_timestamp())",
                    (sid, pid, uuid4()),
                )

        app = create_app()
        worker_db = Database("worker")
        try:
            async with (
                app.router.lifespan_context(app),
                AsyncClient(transport=ASGITransport(app=app), base_url="http://localhost") as cli,
            ):
                created_goals: list[str] = []
                for pid, sid, zone in users:
                    hdr = {"Authorization": f"Bearer {keys.issue_access(pid, sid)[0]}"}
                    expected_date = datetime.now(ZoneInfo(zone)).date().isoformat()
                    today_res = await cli.get("/v1/me/today", headers=hdr)
                    assert today_res.status_code == 200
                    assert today_res.json()["local_date"] == expected_date

                    g = await cli.post(
                        "/v1/goals",
                        headers=hdr,
                        json={"title": f"Goal {zone}", "target": 15, "unit": "minutes"},
                    )
                    assert g.status_code == 201
                    gid = g.json()["id"]
                    created_goals.append(gid)

                    # Clock tampering rejected (future date -> 409).
                    future_date = (
                        datetime.now(ZoneInfo(zone)).date() + timedelta(days=2)
                    ).isoformat()
                    assert (
                        await cli.post(
                            f"/v1/goals/{gid}/logs",
                            headers=hdr,
                            json={"client_uuid": str(uuid4()), "amount": 5, "date": future_date},
                        )
                    ).status_code == 409

                    # Log -> edit -> reconcile streak -> verify feed & history converge.
                    cu = str(uuid4())
                    l1 = await cli.post(
                        f"/v1/goals/{gid}/logs",
                        headers=hdr,
                        json={"client_uuid": cu, "amount": 10, "date": expected_date},
                    )
                    assert l1.status_code == 201
                    lid = l1.json()["id"]

                    p1 = await cli.patch(
                        f"/v1/logs/{lid}",
                        headers=hdr,
                        json={"amount": 15, "version": 1},
                    )
                    assert p1.status_code == 200
                    assert p1.json()["instance_kept"] is True

                    ev = Event(
                        event_id=uuid4(),
                        stream=uuid4(),
                        seq=1,
                        kind="activity.log.revised",
                        resource_id=UUID(lid),
                        version=2,
                        occurred_at=datetime.now(UTC),
                    )
                    async with worker_db.transaction() as session:
                        await streak_reconcile_effect(session, ev)

                    hist = await cli.get(f"/v1/goals/{gid}/history", headers=hdr)
                    assert hist.status_code == 200
                    assert hist.json()["current_streak"] == 1

                    feed = await cli.get(f"/v1/me/feed?date={expected_date}", headers=hdr)
                    assert feed.status_code == 200
                    assert len(feed.json()["items"]) == 1
                    assert feed.json()["items"][0]["amount"] == 15

                # Cross-owner isolation across zones.
                hdr_ny = {
                    "Authorization": f"Bearer {keys.issue_access(users[1][0], users[1][1])[0]}"
                }
                assert (
                    await cli.get(f"/v1/goals/{created_goals[0]}/history", headers=hdr_ny)
                ).status_code == 404
        finally:
            await worker_db.engine.dispose()
