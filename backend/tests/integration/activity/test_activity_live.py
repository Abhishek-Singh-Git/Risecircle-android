"""Live PostgreSQL + Redis + FastAPI integration tests for S28 activity logs."""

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
from httpx import ASGITransport, AsyncClient
from psycopg import sql
from testcontainers.core.container import DockerContainer

from app.core.security.jwt import JwtKeySet
from app.domains.goals.progress.registry import (
    clear_credit_reconcilers,
    register_credit_reconciler,
)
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


def test_activity_logs_and_cutoff_live(monkeypatch: pytest.MonkeyPatch) -> None:
    with asyncio.Runner(loop_factory=asyncio.SelectorEventLoop) as runner:
        runner.run(_exercise_activity(monkeypatch))


async def _exercise_activity(monkeypatch: pytest.MonkeyPatch) -> None:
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
    monkeypatch.setenv("JWT_PUBLIC_KEYS", json.dumps({"s28-kid": pub}))
    monkeypatch.setenv("JWT_ACTIVE_KID", "s28-kid")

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
        command.upgrade(cfg, "s28_001")
        monkeypatch.delenv("DB_MIGRATOR_PASSWORD", raising=False)

        alice, bob = uuid4(), uuid4()
        s_alice, s_bob = uuid4(), uuid4()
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
                    "INSERT INTO profile.zone_periods("
                    "id, principal_id, zone, effective_from, week_key"
                    ") VALUES (%s, %s, 'UTC', clock_timestamp(), '2026-W50')",
                    (uuid4(), pid),
                )
                owner_conn.execute(
                    "INSERT INTO sessions.sessions("
                    "id, principal_id, family_id, device_id, created_at, expires_at, last_seen_at"
                    ") VALUES (%s, %s, %s, 'dev', clock_timestamp(), "
                    "clock_timestamp() + interval '1 day', clock_timestamp())",
                    (sid, pid, uuid4()),
                )

        h_alice = {"Authorization": f"Bearer {keys.issue_access(alice, s_alice)[0]}"}
        h_bob = {"Authorization": f"Bearer {keys.issue_access(bob, s_bob)[0]}"}

        reconciled: list[tuple[int, bool]] = []

        async def _hook(
            _s: object,
            _owner: object,
            _goal: object,
            _date: object,
            logged_total: int,
            kept: bool,
        ) -> None:
            reconciled.append((logged_total, kept))

        register_credit_reconciler("test_s28", _hook)
        app = create_app()
        try:
            async with (
                app.router.lifespan_context(app),
                AsyncClient(transport=ASGITransport(app=app), base_url="http://localhost") as cli,
            ):
                g1 = await cli.post(
                    "/v1/goals",
                    headers=h_alice,
                    json={"title": "Pushups", "target": 20, "unit": "count"},
                )
                assert g1.status_code == 201
                g1_id = g1.json()["id"]
                today_str = datetime.now(UTC).date().isoformat()
                yesterday_str = (datetime.now(UTC).date() - timedelta(days=1)).isoformat()

                # 1. Backdated/future date rejected with 409.
                assert (
                    await cli.post(
                        f"/v1/goals/{g1_id}/logs",
                        headers=h_alice,
                        json={
                            "client_uuid": str(uuid4()),
                            "amount": 5,
                            "date": yesterday_str,
                        },
                    )
                ).status_code == 409

                # 2. Idempotent log creation & conflict on changed duplicate.
                cu1 = str(uuid4())
                l1 = await cli.post(
                    f"/v1/goals/{g1_id}/logs",
                    headers=h_alice,
                    json={"client_uuid": cu1, "amount": 10, "date": today_str},
                )
                assert l1.status_code == 201
                assert l1.json()["instance_logged_total"] == 10
                assert l1.json()["instance_kept"] is False
                l1_id = l1.json()["id"]

                l1_dup = await cli.post(
                    f"/v1/goals/{g1_id}/logs",
                    headers=h_alice,
                    json={"client_uuid": cu1, "amount": 10, "date": today_str},
                )
                assert l1_dup.status_code == 201
                assert l1_dup.json()["id"] == l1_id

                assert (
                    await cli.post(
                        f"/v1/goals/{g1_id}/logs",
                        headers=h_alice,
                        json={"client_uuid": cu1, "amount": 15, "date": today_str},
                    )
                ).status_code == 409

                # 3. Edit within 24h reaches target -> kept = True, hook invoked.
                p1 = await cli.patch(
                    f"/v1/logs/{l1_id}",
                    headers=h_alice,
                    json={"amount": 25, "version": 1},
                )
                assert p1.status_code == 200
                assert p1.json()["instance_logged_total"] == 25
                assert p1.json()["instance_kept"] is True
                assert reconciled == [(10, False), (25, True)]

                # 4. Cross-owner isolation.
                assert (
                    await cli.patch(
                        f"/v1/logs/{l1_id}",
                        headers=h_bob,
                        json={"amount": 1, "version": 2},
                    )
                ).status_code == 404
                assert (await cli.get("/v1/me/feed", headers=h_bob)).json()["items"] == []

                # 5. Exactly 24h -> PATCH returns 403, DELETE still allowed for privacy!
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
                        "UPDATE activity.activity_logs "
                        "SET logged_at = clock_timestamp() - interval '24 hours' "
                        "WHERE id = %s",
                        (l1_id,),
                    )

                assert (
                    await cli.patch(
                        f"/v1/logs/{l1_id}",
                        headers=h_alice,
                        json={"amount": 30, "version": 2},
                    )
                ).status_code == 403

                assert (await cli.delete(f"/v1/logs/{l1_id}", headers=h_alice)).status_code == 204
                assert (await cli.get("/v1/me/feed", headers=h_alice)).json()["items"] == []
                today_after = await cli.get("/v1/me/today", headers=h_alice)
                assert today_after.json()["instances"][0]["logged_total"] == 0
                assert today_after.json()["instances"][0]["kept"] is False
        finally:
            clear_credit_reconcilers()
