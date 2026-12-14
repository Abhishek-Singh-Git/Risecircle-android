"""Live PostgreSQL + Redis + FastAPI tests for S57 usage bonus and daily totals."""

from __future__ import annotations

import asyncio
import json
import secrets
import time
from datetime import UTC, date, datetime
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
from app.domains.competition.daily.service import (
    apply_daily_usage_observation,
    compute_usage_bonus,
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
        .public_bytes(
            serialization.Encoding.PEM,
            serialization.PublicFormat.SubjectPublicKeyInfo,
        )
        .decode()
    )
    return priv, pub


def test_daily_scores_live(monkeypatch: pytest.MonkeyPatch) -> None:
    # Formula checks: 0, 180, 360, 500 min -> 30, 15, 0, 0; incomplete/missing -> None
    assert compute_usage_bonus(0, complete=True, day_closed=True) == 30
    assert compute_usage_bonus(180 * 60, complete=True, day_closed=True) == 15
    assert compute_usage_bonus(360 * 60, complete=True, day_closed=True) == 0
    assert compute_usage_bonus(500 * 60, complete=True, day_closed=True) == 0
    assert compute_usage_bonus(0, complete=False, day_closed=True) is None
    assert compute_usage_bonus(None, complete=True, day_closed=True) is None
    assert compute_usage_bonus(0, complete=True, day_closed=False) is None

    with asyncio.Runner(loop_factory=asyncio.SelectorEventLoop) as runner:
        runner.run(_exercise_daily_scores_live(monkeypatch))


async def _exercise_daily_scores_live(monkeypatch: pytest.MonkeyPatch) -> None:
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
    monkeypatch.setenv("JWT_PUBLIC_KEYS", json.dumps({"test-s57": pub}))
    monkeypatch.setenv("JWT_ACTIVE_KID", "test-s57")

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

        p1_id, stranger_id = uuid4(), uuid4()
        s_p1, s_str = uuid4(), uuid4()
        circle_id = uuid4()
        d1 = date(2026, 12, 13)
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
                for uid, sid in ((p1_id, s_p1), (stranger_id, s_str)):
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
                    "VALUES (%s, 'Daily Circle', 'daily circle', 6, %s, 'h')",
                    (circle_id, p1_id),
                )
                admin.execute(
                    "INSERT INTO circles.membership_periods "
                    "(id, circle_id, principal_id, role, joined_at) "
                    "VALUES (%s, %s, %s, 'leader', clock_timestamp() - interval '1 hour')",
                    (uuid4(), circle_id, p1_id),
                )

        worker_db = Database("worker")
        try:
            async with worker_db.transaction() as session:
                b = await apply_daily_usage_observation(
                    session,
                    member_id=p1_id,
                    circle_id=circle_id,
                    local_date=d1,
                    observation_revision=1,
                    observed_seconds=180 * 60,
                    complete=True,
                    day_closed=True,
                    now=now,
                )
                assert b == 15
                # Stale revision ignored
                b_stale = await apply_daily_usage_observation(
                    session,
                    member_id=p1_id,
                    circle_id=circle_id,
                    local_date=d1,
                    observation_revision=1,
                    observed_seconds=0,
                    complete=True,
                    day_closed=True,
                    now=now,
                )
                assert b_stale == 15
        finally:
            await worker_db.engine.dispose()

        app = create_app()
        keys = JwtKeySet.from_env()
        p1_hdr = {"Authorization": f"Bearer {keys.issue_access(p1_id, s_p1)[0]}"}
        str_hdr = {"Authorization": f"Bearer {keys.issue_access(stranger_id, s_str)[0]}"}

        async with (
            app.router.lifespan_context(app),
            AsyncClient(transport=ASGITransport(app=app), base_url="http://localhost") as cli,
        ):
            r_str = await cli.get(
                f"/v1/me/scores/{d1.isoformat()}?circle_id={circle_id}", headers=str_hdr
            )
            assert r_str.status_code == 403

            r_ok = await cli.get(
                f"/v1/me/scores/{d1.isoformat()}?circle_id={circle_id}", headers=p1_hdr
            )
            assert r_ok.status_code == 200
            body = r_ok.json()
            assert body["usage_available"] is True
            assert body["usage_points"] == 15
            assert body["total"] == 15
            assert body["provisional"] is False
