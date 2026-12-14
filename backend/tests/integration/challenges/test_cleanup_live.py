"""Live PostgreSQL + Redis + FastAPI tests for S54 list cleanup & appeal history."""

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

from app.core.db.runtime import Database
from app.core.security.jwt import JwtKeySet
from app.jobs.challenge_cleanup.processor import run_challenge_list_cleanup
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


def test_challenge_cleanup_live(monkeypatch: pytest.MonkeyPatch) -> None:
    with asyncio.Runner(loop_factory=asyncio.SelectorEventLoop) as runner:
        runner.run(_exercise_cleanup_live(monkeypatch))


async def _exercise_cleanup_live(monkeypatch: pytest.MonkeyPatch) -> None:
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
    monkeypatch.setenv("JWT_PUBLIC_KEYS", json.dumps({"test-s54": pub}))
    monkeypatch.setenv("JWT_ACTIVE_KID", "test-s54")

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

        rev_id, p1_id = uuid4(), uuid4()
        s_rev, s_p1 = uuid4(), uuid4()
        circle_id = uuid4()
        ch_active, ch_done = uuid4(), uuid4()
        a_active, a_done = uuid4(), uuid4()
        now = datetime.now(UTC)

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
                for uid, sid in ((rev_id, s_rev), (p1_id, s_p1)):
                    admin.execute(
                        "INSERT INTO identity.principals "
                        "(id, kind, state, created_at, activated_at) "
                        "VALUES (%s, 'user', 'active', clock_timestamp(), clock_timestamp())",
                        (uid,),
                    )
                    admin.execute(
                        "INSERT INTO sessions.sessions "
                        "(id, principal_id, family_id, device_id, created_at, expires_at, "
                        "last_seen_at) VALUES (%s, %s, %s, 'dev', clock_timestamp(), "
                        "clock_timestamp() + interval '1 day', clock_timestamp())",
                        (sid, uid, uuid4()),
                    )
                admin.execute(
                    "INSERT INTO circles.circles "
                    "(id, name_display, name_normalized, capacity, leader_id, invite_secret_hash) "
                    "VALUES (%s, 'Cleanup Circle', 'cleanup circle', 6, %s, 'h')",
                    (circle_id, rev_id),
                )
                admin.execute(
                    "INSERT INTO circles.membership_periods "
                    "(id, circle_id, principal_id, role, joined_at) "
                    "VALUES (%s, %s, %s, 'leader', clock_timestamp() - interval '1 hour'), "
                    "(%s, %s, %s, 'member', clock_timestamp() - interval '1 hour')",
                    (uuid4(), circle_id, rev_id, uuid4(), circle_id, p1_id),
                )
                admin.execute("SELECT set_config('rise.scope', 'worker:challenges', true)")
                for ch_id, aid, state, settled in (
                    (ch_active, a_active, "waiting_review", None),
                    (ch_done, a_done, "failed", now),
                ):
                    admin.execute(
                        "INSERT INTO challenges.challenges "
                        "(id, circle_id, creator_id, conditions, deadline, mode) "
                        "VALUES (%s, %s, %s, %s, %s, 'manual_proof')",
                        (ch_id, circle_id, rev_id, f"Cond {state}", now + timedelta(days=1)),
                    )
                    admin.execute(
                        "INSERT INTO challenges.challenge_attempts "
                        "(id, challenge_id, circle_id, participant_id, reviewer_id, "
                        "mode, state, version, deadline, settled_at) "
                        "VALUES (%s, %s, %s, %s, %s, 'manual_proof', %s, 3, %s, %s)",
                        (
                            aid,
                            ch_id,
                            circle_id,
                            p1_id,
                            rev_id,
                            state,
                            now + timedelta(days=1),
                            settled,
                        ),
                    )
                admin.execute(
                    "INSERT INTO challenges.attempt_results "
                    "(attempt_id, outcome, reason, source, revision, resolved_at) "
                    "VALUES (%s, 'failed', 'reviewer_fail', 'human_review', 1, %s)",
                    (a_done, now),
                )

        worker_db = Database("worker")
        try:
            # Sweep 1 archives only terminal a_done, leaving waiting_review a_active visible
            assert await run_challenge_list_cleanup(worker_db, now=now) == 1
            # Sweep 2 is idempotent (0 archived)
            assert await run_challenge_list_cleanup(worker_db, now=now + timedelta(hours=12)) == 0
        finally:
            await worker_db.engine.dispose()

        app = create_app()
        keys = JwtKeySet.from_env()
        p1_hdr = {"Authorization": f"Bearer {keys.issue_access(p1_id, s_p1)[0]}"}

        async with (
            app.router.lifespan_context(app),
            AsyncClient(transport=ASGITransport(app=app), base_url="http://localhost") as cli,
        ):
            r_act = await cli.get("/v1/me/challenges?view=active", headers=p1_hdr)
            assert r_act.status_code == 200
            assert len(r_act.json()["challenges"]) == 1

            r_hist = await cli.get("/v1/me/challenges?view=history", headers=p1_hdr)
            assert r_hist.status_code == 200
            assert len(r_hist.json()["challenges"]) == 1

            # Open appeal on archived item -> still works!
            r_app = await cli.post(
                f"/v1/attempts/{a_done}/disputes",
                headers=p1_hdr,
                json={"statement": "Appealing archived result"},
            )
            assert r_app.status_code == 201
