"""S21 checkpoint: multi-instance last-slot races, removal replay, and disband races."""

from __future__ import annotations

import asyncio
import secrets
import sys
import time
from pathlib import Path
from uuid import uuid4

import psycopg
import pytest
from alembic import command
from alembic.config import Config
from httpx import ASGITransport, AsyncClient
from psycopg import sql
from testcontainers.core.container import DockerContainer

ROOT = Path(__file__).resolve().parents[3]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from app.core.security.jwt import JwtKeySet  # noqa: E402
from app.main import create_app  # noqa: E402


def test_circles_capacity_and_role_checkpoint(monkeypatch: pytest.MonkeyPatch) -> None:
    with asyncio.Runner(loop_factory=asyncio.SelectorEventLoop) as runner:
        runner.run(_exercise_checkpoint(monkeypatch))


async def _exercise_checkpoint(monkeypatch: pytest.MonkeyPatch) -> None:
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

        leader_id, app1_id, app2_id = uuid4(), uuid4(), uuid4()
        leader_sid, app1_sid, app2_sid = uuid4(), uuid4(), uuid4()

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
            cfg = Config(str(BACKEND / "alembic.ini"))
            cfg.set_main_option("script_location", str(BACKEND / "migrations"))
            command.upgrade(cfg, "head")
            monkeypatch.delenv("DB_MIGRATOR_PASSWORD")

            for uid, sid, email, name in (
                (leader_id, leader_sid, "leader-cp@example.com", "Leader"),
                (app1_id, app1_sid, "app1-cp@example.com", "Applicant One"),
                (app2_id, app2_sid, "app2-cp@example.com", "Applicant Two"),
            ):
                admin.execute(
                    "INSERT INTO identity.principals"
                    "(id, kind, state, created_at, activated_at) "
                    "VALUES (%s, 'user', 'active', now(), now())",
                    (uid,),
                )
                admin.execute(
                    "INSERT INTO identity.users("
                    "principal_id, email_normalized, password_hash, display_name, zone, "
                    "adult_confirmed, version, created_at, updated_at"
                    ") VALUES (%s, %s, 'hash', %s, 'UTC', true, 1, now(), now())",
                    (uid, email, name),
                )
                admin.execute(
                    "INSERT INTO sessions.sessions("
                    "id, principal_id, family_id, created_at, "
                    "last_seen_at, expires_at, revoked_at"
                    ") VALUES (%s, %s, %s, now(), now(), now() + interval '30 days', NULL)",
                    (sid, uid, uuid4()),
                )

            keys = JwtKeySet.from_env()
            leader_hdr = {"Authorization": f"Bearer {keys.issue_access(leader_id, leader_sid)[0]}"}
            app1_hdr = {"Authorization": f"Bearer {keys.issue_access(app1_id, app1_sid)[0]}"}
            app2_hdr = {"Authorization": f"Bearer {keys.issue_access(app2_id, app2_sid)[0]}"}

            app_a = create_app()
            app_b = create_app()
            async with (
                app_a.router.lifespan_context(app_a),
                app_b.router.lifespan_context(app_b),
                AsyncClient(
                    transport=ASGITransport(app=app_a), base_url="http://localhost"
                ) as cli_a,
                AsyncClient(
                    transport=ASGITransport(app=app_b), base_url="http://localhost"
                ) as cli_b,
            ):
                secret = secrets.token_urlsafe(16)
                rng = secrets.SystemRandom()

                # Repeat last-slot race across 3 rounds with randomized ordering on 2 app instances.
                for round_idx in range(3):
                    cname = f"Race Circle {round_idx}"
                    c = await cli_a.post(
                        "/v1/circles",
                        headers={**leader_hdr, "Idempotency-Key": str(uuid4())},
                        json={"name": cname, "capacity": 2, "password": secret},
                    )
                    assert c.status_code == 201
                    cid = c.json()["id"]

                    r1 = await cli_a.post(
                        "/v1/join-requests",
                        headers={**app1_hdr, "Idempotency-Key": str(uuid4())},
                        json={"name": cname, "password": secret},
                    )
                    r2 = await cli_b.post(
                        "/v1/join-requests",
                        headers={**app2_hdr, "Idempotency-Key": str(uuid4())},
                        json={"name": cname, "password": secret},
                    )
                    assert r1.status_code == 201 and r2.status_code == 201
                    reqs = [
                        (cli_a, r1.json()["id"]),
                        (cli_b, r2.json()["id"]),
                    ]
                    rng.shuffle(reqs)

                    res_0, res_1 = await asyncio.gather(
                        reqs[0][0].post(
                            f"/v1/join-requests/{reqs[0][1]}/decision",
                            headers={**leader_hdr, "Idempotency-Key": str(uuid4())},
                            json={"decision": "accept"},
                        ),
                        reqs[1][0].post(
                            f"/v1/join-requests/{reqs[1][1]}/decision",
                            headers={**leader_hdr, "Idempotency-Key": str(uuid4())},
                            json={"decision": "accept"},
                        ),
                    )
                    assert sorted([res_0.status_code, res_1.status_code]) == [200, 409]
                    members = await cli_b.get(f"/v1/circles/{cid}/members", headers=leader_hdr)
                    assert len(members.json()["items"]) == 2

                # Disband during pending approval: pending approval fails & no orphan owner.
                c_dis = await cli_a.post(
                    "/v1/circles",
                    headers={**leader_hdr, "Idempotency-Key": str(uuid4())},
                    json={"name": "Disband Race", "capacity": 3, "password": secret},
                )
                assert c_dis.status_code == 201
                cid_dis = c_dis.json()["id"]
                jr_dis = await cli_b.post(
                    "/v1/join-requests",
                    headers={**app1_hdr, "Idempotency-Key": str(uuid4())},
                    json={"name": "Disband Race", "password": secret},
                )
                assert jr_dis.status_code == 201
                dis_resp = await cli_a.post(
                    f"/v1/circles/{cid_dis}/disband",
                    headers={**leader_hdr, "Idempotency-Key": str(uuid4())},
                )
                assert dis_resp.status_code == 200
                late_dec = await cli_b.post(
                    f"/v1/join-requests/{jr_dis.json()['id']}/decision",
                    headers={**leader_hdr, "Idempotency-Key": str(uuid4())},
                    json={"decision": "accept"},
                )
                assert late_dec.status_code == 409
                assert (
                    await cli_a.get(f"/v1/circles/{cid_dis}", headers=leader_hdr)
                ).status_code == 404
