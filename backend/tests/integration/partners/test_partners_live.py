"""Live PostgreSQL + Redis + FastAPI integration tests for S34 partner rotation."""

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
from app.core.outbox.events import Event
from app.core.security.jwt import JwtKeySet
from app.domains.partners.service import assign_partner_for_doer
from app.jobs.partners.processor import partner_rotation_effect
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


def test_partner_rotation_and_cap_live(monkeypatch: pytest.MonkeyPatch) -> None:
    with asyncio.Runner(loop_factory=asyncio.SelectorEventLoop) as runner:
        runner.run(_exercise_partners(monkeypatch))


async def _exercise_partners(monkeypatch: pytest.MonkeyPatch) -> None:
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
    monkeypatch.setenv("JWT_PUBLIC_KEYS", json.dumps({"s34-kid": pub}))
    monkeypatch.setenv("JWT_ACTIVE_KID", "s34-kid")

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
        command.upgrade(cfg, "s34_001")
        monkeypatch.delenv("DB_MIGRATOR_PASSWORD", raising=False)

        # 5-member circle: 3 doers (d1, d2, d3) and 2 helpers (h1 < h2 sorted by UUID).
        d1, d2, d3 = uuid4(), uuid4(), uuid4()
        h1, h2 = sorted([uuid4(), uuid4()])
        members = [d1, d2, d3, h1, h2]
        sessions = {m: uuid4() for m in members}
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
            for m in members:
                owner_conn.execute(
                    "INSERT INTO identity.principals(id, kind, state, created_at, activated_at) "
                    "VALUES (%s, 'user', 'active', clock_timestamp(), clock_timestamp())",
                    (m,),
                )
                owner_conn.execute(
                    "INSERT INTO profile.zone_periods("
                    "id, principal_id, zone, effective_from, week_key"
                    ") VALUES (%s, %s, 'UTC', clock_timestamp(), '2026-W50')",
                    (uuid4(), m),
                )
                owner_conn.execute(
                    "INSERT INTO sessions.sessions("
                    "id, principal_id, family_id, device_id, created_at, expires_at, last_seen_at"
                    ") VALUES (%s, %s, %s, 'dev', clock_timestamp(), "
                    "clock_timestamp() + interval '1 day', clock_timestamp())",
                    (sessions[m], m, uuid4()),
                )

            owner_conn.execute(
                "INSERT INTO circles.circles("
                "id, name_display, name_normalized, capacity, leader_id, invite_secret_hash"
                ") VALUES (%s, 'Five Circle', 'five circle', 8, %s, 'h1')",
                (c1, d1),
            )
            for idx, m in enumerate(members):
                owner_conn.execute(
                    "INSERT INTO circles.membership_periods("
                    "id, circle_id, principal_id, role, joined_at"
                    ") VALUES (%s, %s, %s, %s, clock_timestamp() - interval '1 hour')",
                    (uuid4(), c1, m, "leader" if idx == 0 else "member"),
                )

        hdrs = {
            m: {"Authorization": f"Bearer {keys.issue_access(m, sessions[m])[0]}"} for m in members
        }
        today = datetime.now(UTC).date().isoformat()
        exp_ok = (datetime.now(UTC) + timedelta(days=7)).isoformat()

        app = create_app()
        worker_db = Database("worker")
        try:
            async with (
                app.router.lifespan_context(app),
                AsyncClient(transport=ASGITransport(app=app), base_url="http://localhost") as cli,
            ):
                # 1. Each doer offers & gets accepted contracts with h1 and h2.
                for d in (d1, d2, d3):
                    for h in (h1, h2):
                        off = await cli.post(
                            f"/v1/circles/{c1}/contracts",
                            headers=hdrs[d],
                            json={"helper_id": str(h), "scopes": ["total"], "expires_at": exp_ok},
                        )
                        assert off.status_code == 201
                        cid = off.json()["id"]
                        acc = await cli.post(
                            f"/v1/contracts/{cid}/accept",
                            headers=hdrs[h],
                            json={"version": 1},
                        )
                        assert acc.status_code == 200

                # 2. h1 and h2 opt into availability for today.
                for h in (h1, h2):
                    av = await cli.put(
                        "/v1/me/availability",
                        headers=hdrs[h],
                        json={"circle_id": str(c1), "date": today, "available": True},
                    )
                    assert av.status_code == 200

                # 3. Assign d1 -> h1 (load=1), d2 -> h2 (lowest load=0!), d3 -> h1 (load=2).
                a1 = await assign_partner_for_doer(worker_db, circle_id=c1, doer_id=d1)
                a2 = await assign_partner_for_doer(worker_db, circle_id=c1, doer_id=d2)
                a3 = await assign_partner_for_doer(worker_db, circle_id=c1, doer_id=d3)
                assert a1 == h1
                assert a2 == h2
                assert a3 == h1

                # 4. h1 withdraws availability -> d1 and d3 reassigned (h2 capped at 2).
                w1 = await cli.put(
                    "/v1/me/availability",
                    headers=hdrs[h1],
                    json={"circle_id": str(c1), "date": today, "available": False},
                )
                assert w1.status_code == 200

                d1_assign = await cli.get("/v1/me/assignments", headers=hdrs[d1])
                assert d1_assign.status_code == 200
                assert d1_assign.json()["items"][0]["helper_id"] == str(h2)

                # 5. Membership revocation withdraws h2's assignments.
                ev = Event(
                    event_id=uuid4(),
                    stream=c1,
                    seq=1,
                    kind="circles.membership.revoked",
                    resource_id=h2,
                    version=1,
                    occurred_at=datetime.now(UTC),
                )
                async with worker_db.transaction() as session:
                    await partner_rotation_effect(session, ev)

                d1_after = await cli.get("/v1/me/assignments", headers=hdrs[d1])
                assert d1_after.json()["items"] == []
        finally:
            await worker_db.engine.dispose()
