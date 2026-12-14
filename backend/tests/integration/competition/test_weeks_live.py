"""Live PostgreSQL + Redis + FastAPI tests for S58 weekly standings reset & corrections."""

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
from sqlalchemy import text
from testcontainers.core.container import DockerContainer

from app.core.db.runtime import Database
from app.core.security.jwt import JwtKeySet
from app.domains.competition.weeks.service import recompute_week_standings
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


def test_weeks_standings_and_reset_live(monkeypatch: pytest.MonkeyPatch) -> None:
    with asyncio.Runner(loop_factory=asyncio.SelectorEventLoop) as runner:
        runner.run(_exercise_weeks_live(monkeypatch))


async def _exercise_weeks_live(monkeypatch: pytest.MonkeyPatch) -> None:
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
    monkeypatch.setenv("JWT_PUBLIC_KEYS", json.dumps({"test-s58": pub}))
    monkeypatch.setenv("JWT_ACTIVE_KID", "test-s58")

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

        p1_id, p2_id, p3_id = uuid4(), uuid4(), uuid4()
        s1, s2, s3 = uuid4(), uuid4(), uuid4()
        circle_id = uuid4()
        w1 = date(2026, 12, 7)
        w2 = date(2026, 12, 14)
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
                for uid, sid in ((p1_id, s1), (p2_id, s2), (p3_id, s3)):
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
                    "VALUES (%s, 'Weeks Circle', 'weeks circle', 6, %s, 'h')",
                    (circle_id, p1_id),
                )
                admin.execute(
                    "INSERT INTO circles.membership_periods "
                    "(id, circle_id, principal_id, role, joined_at) "
                    "VALUES (%s, %s, %s, 'leader', clock_timestamp() - interval '1 hour'), "
                    "(%s, %s, %s, 'member', clock_timestamp() - interval '1 hour'), "
                    "(%s, %s, %s, 'member', clock_timestamp() - interval '1 hour')",
                    (
                        uuid4(),
                        circle_id,
                        p1_id,
                        uuid4(),
                        circle_id,
                        p2_id,
                        uuid4(),
                        circle_id,
                        p3_id,
                    ),
                )
                admin.execute("SELECT set_config('rise.scope', 'worker:competition', true)")
                # Week 1: p1=30, p2=30, p3=10 -> dense ranks 1, 1, 2
                for pid, pts in ((p1_id, 30), (p2_id, 30), (p3_id, 10)):
                    admin.execute(
                        "INSERT INTO competition.member_days "
                        "(id, circle_id, principal_id, local_date, total_points) "
                        "VALUES (%s, %s, %s, %s, %s)",
                        (uuid4(), circle_id, pid, w1, pts),
                    )
                admin.execute(
                    "INSERT INTO competition.xp_balances "
                    "(principal_id, xp_total, verified_win_count) "
                    "VALUES (%s, 100, 10)",
                    (p1_id,),
                )

        worker_db = Database("worker")
        try:
            async with worker_db.transaction() as session:
                rev1 = await recompute_week_standings(
                    session, circle_id=circle_id, week_start=w1, provisional=False, as_of=now
                )
                assert rev1 == 1
                # Week 2 fresh reset: everyone starts at 0
                rev2 = await recompute_week_standings(
                    session, circle_id=circle_id, week_start=w2, provisional=True, as_of=now
                )
                assert rev2 == 1
                # Prior-week correction on w1: p3 gets +15 -> revision 2 on w1, w2 stays 0
                await session.execute(
                    text(
                        "UPDATE competition.member_days SET total_points = 25 "
                        "WHERE circle_id = :cid AND principal_id = :p3 AND local_date = :d"
                    ),
                    {"cid": circle_id, "p3": p3_id, "d": w1},
                )
                rev1_b = await recompute_week_standings(
                    session, circle_id=circle_id, week_start=w1, provisional=False, as_of=now
                )
                assert rev1_b == 2
        finally:
            await worker_db.engine.dispose()

        app = create_app()
        keys = JwtKeySet.from_env()
        p1_hdr = {"Authorization": f"Bearer {keys.issue_access(p1_id, s1)[0]}"}

        async with (
            app.router.lifespan_context(app),
            AsyncClient(transport=ASGITransport(app=app), base_url="http://localhost") as cli,
        ):
            r_w1 = await cli.get(
                f"/v1/circles/{circle_id}/rankings?week={w1.isoformat()}", headers=p1_hdr
            )
            assert r_w1.status_code == 200
            b1 = r_w1.json()
            assert b1["revision"] == 2
            ranks = [e["rank"] for e in b1["entries"]]
            assert ranks == [1, 1, 2]

            r_w2 = await cli.get(
                f"/v1/circles/{circle_id}/rankings?week={w2.isoformat()}", headers=p1_hdr
            )
            assert r_w2.status_code == 200
            assert all(e["score"] == 0 for e in r_w2.json()["entries"])

            r_prog = await cli.get("/v1/me/progression", headers=p1_hdr)
            assert r_prog.status_code == 200
            assert r_prog.json()["xp_total"] == 100
