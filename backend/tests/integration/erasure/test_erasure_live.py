"""Live PostgreSQL + Redis + FastAPI tests for S64 account erasure cascade."""

from __future__ import annotations

import asyncio
import json
import secrets
import time
from datetime import UTC, datetime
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
from sqlalchemy import text
from testcontainers.core.container import DockerContainer

from app.core.db.runtime import Database
from app.core.security.jwt import JwtKeySet
from app.domains.erasure.service import execute_erasure_cascade
from app.domains.identity.security import hash_password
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


def test_erasure_cascade_live(monkeypatch: pytest.MonkeyPatch) -> None:
    with asyncio.Runner(loop_factory=asyncio.SelectorEventLoop) as runner:
        runner.run(_exercise_erasure_live(monkeypatch))


async def _exercise_erasure_live(monkeypatch: pytest.MonkeyPatch) -> None:
    priv, pub = _rsa_pem_pair()
    secret = secrets.token_hex(32)
    redis_secret = secrets.token_hex(32)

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
    monkeypatch.setenv("JWT_PRIVATE_KEY", priv)
    monkeypatch.setenv("JWT_PUBLIC_KEYS", json.dumps({"test-s64": pub}))
    monkeypatch.setenv("JWT_ACTIVE_KID", "test-s64")

    pg_box = DockerContainer("postgres:17.6-bookworm").with_exposed_ports(5432)
    pg_box.with_env("POSTGRES_PASSWORD", secret).with_env("POSTGRES_DB", "rise_test")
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

        pid = uuid4()
        sid = uuid4()
        circle_id = uuid4()
        goal_id = uuid4()
        now = datetime.now(UTC)
        pw_plain = "CorrectHorseBatteryStaple99!"
        pw_hash = await hash_password(pw_plain)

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
            command.upgrade(cfg, "head")
            command.check(cfg)
            monkeypatch.delenv("DB_MIGRATOR_PASSWORD", raising=False)

            with admin.transaction():
                admin.execute("SET LOCAL ROLE rise_owner")
                admin.execute(
                    "INSERT INTO identity.principals "
                    "(id, kind, state, created_at, activated_at) "
                    "VALUES (%s, 'user', 'active', %s, %s)",
                    (pid, now, now),
                )
                admin.execute(
                    "INSERT INTO identity.users "
                    "(principal_id, email_normalized, password_hash, display_name, "
                    " zone, adult_confirmed, created_at) "
                    "VALUES (%s, 'erase@example.com', %s, 'Erase Me', 'UTC', true, %s)",
                    (pid, pw_hash, now),
                )
                admin.execute(
                    "INSERT INTO sessions.sessions "
                    "(id, principal_id, family_id, device_id, created_at, expires_at, "
                    "last_seen_at) VALUES (%s, %s, %s, 'dev', clock_timestamp(), "
                    "clock_timestamp() + interval '1 day', clock_timestamp())",
                    (sid, pid, uuid4()),
                )
                admin.execute(
                    "INSERT INTO circles.circles "
                    "(id, name_display, name_normalized, capacity, leader_id, invite_secret_hash) "
                    "VALUES (%s, 'Owned Circle', 'owned circle', 6, %s, 'h')",
                    (circle_id, pid),
                )
                admin.execute(
                    "INSERT INTO circles.membership_periods "
                    "(id, circle_id, principal_id, role, joined_at) "
                    "VALUES (%s, %s, %s, 'leader', clock_timestamp() - interval '1 hour')",
                    (uuid4(), circle_id, pid),
                )
                admin.execute("SELECT set_config('rise.scope', 'worker:goals', true)")
                admin.execute(
                    "INSERT INTO goals.goals "
                    "(id, owner_id, title, unit, created_local_date, created_at) "
                    "VALUES (%s, %s, 'Private Goal', 'count', %s, %s)",
                    (goal_id, pid, now.date(), now),
                )
                admin.execute("SELECT set_config('rise.scope', 'worker:competition', true)")
                admin.execute(
                    "INSERT INTO competition.xp_balances "
                    "(principal_id, xp_total, verified_win_count) VALUES (%s, 50, 5)",
                    (pid,),
                )

        app = create_app()
        keys = JwtKeySet.from_env()
        hdr = {"Authorization": f"Bearer {keys.issue_access(pid, sid)[0]}"}

        async with (
            app.router.lifespan_context(app),
            AsyncClient(transport=ASGITransport(app=app), base_url="http://localhost") as cli,
        ):
            # 1. Preflight detects active owned circle blocker
            imp = await cli.get("/v1/me/deletion-impact", headers=hdr)
            assert imp.status_code == 200
            assert imp.json()["can_delete"] is False
            assert len(imp.json()["owned_circles"]) == 1

            blocked_del = await cli.post(
                "/v1/me/deletion", headers=hdr, json={"password": pw_plain}
            )
            assert blocked_del.status_code == 409

            # 2. Disband circle -> preflight clears
            with psycopg.connect(
                host="127.0.0.1",
                port=pg_port,
                dbname="rise_test",
                user="postgres",
                password=secret,
                autocommit=True,
            ) as conn:
                with conn.transaction():
                    conn.execute("SET LOCAL ROLE rise_owner")
                    conn.execute(
                        "UPDATE circles.circles SET state = 'disbanded' WHERE id = %s",
                        (circle_id,),
                    )

            imp2 = await cli.get("/v1/me/deletion-impact", headers=hdr)
            assert imp2.status_code == 200
            assert imp2.json()["can_delete"] is True

            # Wrong password -> 401
            bad_pw = await cli.post(
                "/v1/me/deletion", headers=hdr, json={"password": "WrongPassword!"}
            )
            assert bad_pw.status_code == 401

            # 3. Valid request -> 202 opaque receipt & immediate session revocation
            ok_del = await cli.post("/v1/me/deletion", headers=hdr, json={"password": pw_plain})
            assert ok_del.status_code == 202
            body = ok_del.json()
            req_id = body["request_id"]
            token = body["receipt_token"]
            assert body["status"] == "pending"
            assert token

            # Session is revoked immediately
            assert (await cli.get("/v1/me", headers=hdr)).status_code == 401

            # Public opaque receipt polling works without auth
            rec1 = await cli.get(f"/v1/erasure/receipts/{token}")
            assert rec1.status_code == 200
            assert rec1.json()["status"] == "pending"

        # 4. Run cascade twice (idempotent retry)
        worker_db = Database("worker")
        try:
            async with worker_db.transaction() as session:
                st1 = await execute_erasure_cascade(session, request_id=req_id)
                assert st1 == "completed"
                st2 = await execute_erasure_cascade(session, request_id=req_id)
                assert st2 == "completed"


            # Verify tombstone via fresh admin connection (worker role lacks SELECT on principals)
            with psycopg.connect(
                host="127.0.0.1",
                port=pg_port,
                dbname="rise_test",
                user="postgres",
                password=secret,
                autocommit=True,
            ) as verify_admin:
                verify_admin.execute("SET ROLE rise_owner")
                row = verify_admin.execute(
                    "SELECT state FROM identity.principals WHERE id = %s", (pid,)
                ).fetchone()
                verify_admin.execute("RESET ROLE")
                assert row is not None and row[0] == "tombstone"
        finally:
            await worker_db.engine.dispose()

        async with (
            app.router.lifespan_context(app),
            AsyncClient(transport=ASGITransport(app=app), base_url="http://localhost") as cli,
        ):
            rec2 = await cli.get(f"/v1/erasure/receipts/{token}")
            assert rec2.status_code == 200
            assert rec2.json()["status"] == "completed"
