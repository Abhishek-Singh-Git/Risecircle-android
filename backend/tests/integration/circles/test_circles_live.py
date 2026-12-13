"""Live PostgreSQL + Redis integration tests for S18 circles and pending join requests."""

from __future__ import annotations

import asyncio
import secrets
import time
from pathlib import Path
from uuid import uuid4

import psycopg
import pytest
from alembic import command
from alembic.config import Config
from httpx import ASGITransport, AsyncClient
from psycopg import sql
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from testcontainers.core.container import DockerContainer

from app.core.db.runtime import Database
from app.core.security.jwt import JwtKeySet
from app.main import create_app

ROOT = Path(__file__).resolve().parents[4]


def test_live_circles_and_join_requests(monkeypatch: pytest.MonkeyPatch) -> None:
    with asyncio.Runner(loop_factory=asyncio.SelectorEventLoop) as runner:
        runner.run(_exercise_live_circles(monkeypatch))


async def _exercise_live_circles(monkeypatch: pytest.MonkeyPatch) -> None:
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

        alice_id = uuid4()
        bob_id = uuid4()
        carol_id = uuid4()
        dave_id = uuid4()
        alice_sid = uuid4()
        bob_sid = uuid4()
        carol_sid = uuid4()
        dave_sid = uuid4()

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
            monkeypatch.delenv("DB_MIGRATOR_PASSWORD")

            for uid, sid, email, name in (
                (alice_id, alice_sid, "alice-c@example.com", "Alice"),
                (bob_id, bob_sid, "bob-c@example.com", "Bob"),
                (carol_id, carol_sid, "carol-c@example.com", "Carol"),
                (dave_id, dave_sid, "dave-c@example.com", "Dave"),
            ):
                admin.execute(
                    "INSERT INTO identity.principals(id, kind, state, created_at, activated_at) "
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
                    "id, principal_id, family_id, created_at, last_seen_at, expires_at, revoked_at"
                    ") VALUES (%s, %s, %s, now(), now(), now() + interval '30 days', NULL)",
                    (sid, uid, uuid4()),
                )

            keys = JwtKeySet.from_env()
            alice_hdr = {"Authorization": f"Bearer {keys.issue_access(alice_id, alice_sid)[0]}"}
            bob_hdr = {"Authorization": f"Bearer {keys.issue_access(bob_id, bob_sid)[0]}"}
            carol_hdr = {"Authorization": f"Bearer {keys.issue_access(carol_id, carol_sid)[0]}"}
            dave_hdr = {"Authorization": f"Bearer {keys.issue_access(dave_id, dave_sid)[0]}"}

            app = create_app()
            async with (
                app.router.lifespan_context(app),
                AsyncClient(transport=ASGITransport(app=app), base_url="http://localhost") as cli,
            ):
                secret_1 = secrets.token_urlsafe(16)
                secret_2 = secrets.token_urlsafe(16)

                # 1. Create circle (201) + creator is sole leader; no secret in response.
                c1 = await cli.post(
                    "/v1/circles",
                    headers={**alice_hdr, "Idempotency-Key": str(uuid4())},
                    json={"name": "  Cafe\u0301 Squad ", "capacity": 4, "password": secret_1},
                )
                assert c1.status_code == 201
                circle_id = c1.json()["id"]
                assert c1.json()["role"] == "leader"
                assert c1.json()["member_count"] == 1
                assert "invite_secret_hash" not in c1.json()
                assert "password" not in c1.json()

                # 2. Duplicate normalized name rejected (409).
                c_dup = await cli.post(
                    "/v1/circles",
                    headers={**bob_hdr, "Idempotency-Key": str(uuid4())},
                    json={"name": "café squad", "capacity": 3, "password": secret_1},
                )
                assert c_dup.status_code == 409

                # 3. Wrong name / wrong secret return identical generic 401.
                j_missing = await cli.post(
                    "/v1/join-requests",
                    headers={**bob_hdr, "Idempotency-Key": str(uuid4())},
                    json={"name": "No Such Circle", "password": secret_1},
                )
                j_wrong_pw = await cli.post(
                    "/v1/join-requests",
                    headers={**bob_hdr, "Idempotency-Key": str(uuid4())},
                    json={"name": "café squad", "password": "wrong-secret-value-123"},
                )
                assert j_missing.status_code == 401
                assert j_wrong_pw.status_code == 401
                assert j_missing.json()["error"]["code"] == j_wrong_pw.json()["error"]["code"]

                # 4. Valid join request -> pending; pending confers NO circle read (404).
                j_ok = await cli.post(
                    "/v1/join-requests",
                    headers={**bob_hdr, "Idempotency-Key": str(uuid4())},
                    json={"name": "café squad", "password": secret_1},
                )
                assert j_ok.status_code == 201
                req_id = j_ok.json()["id"]
                assert j_ok.json()["status"] == "pending"

                r_bob_get = await cli.get(f"/v1/circles/{circle_id}", headers=bob_hdr)
                assert r_bob_get.status_code == 404
                mine = await cli.get("/v1/me/join-requests", headers=bob_hdr)
                assert [r["id"] for r in mine.json()["items"]] == [req_id]

                # 5. Duplicate pending request rejected (409).
                j_dup = await cli.post(
                    "/v1/join-requests",
                    headers={**bob_hdr, "Idempotency-Key": str(uuid4())},
                    json={"name": "café squad", "password": secret_1},
                )
                assert j_dup.status_code == 409

                # 6. Withdraw request (204) and verify removed from pending list.
                assert (
                    await cli.delete(f"/v1/join-requests/{req_id}", headers=bob_hdr)
                ).status_code == 204
                mine_after = await cli.get("/v1/me/join-requests", headers=bob_hdr)
                assert mine_after.json()["items"] == []

                # 7. Re-request, then leader rotates secret -> open request cancelled!
                j_ok2 = await cli.post(
                    "/v1/join-requests",
                    headers={**bob_hdr, "Idempotency-Key": str(uuid4())},
                    json={"name": "café squad", "password": secret_1},
                )
                assert j_ok2.status_code == 201

                # Non-leader rotation denied (404).
                rot_bob = await cli.post(
                    f"/v1/circles/{circle_id}/rotate-secret",
                    headers={**bob_hdr, "Idempotency-Key": str(uuid4())},
                    json={"password": secret_2},
                )
                assert rot_bob.status_code == 404

                rot_alice = await cli.post(
                    f"/v1/circles/{circle_id}/rotate-secret",
                    headers={**alice_hdr, "Idempotency-Key": str(uuid4())},
                    json={"password": secret_2},
                )
                assert rot_alice.status_code == 200
                assert rot_alice.json()["invite_generation"] == 2
                assert rot_alice.json()["cancelled_requests"] == 1
                mine_rot = await cli.get("/v1/me/join-requests", headers=bob_hdr)
                assert mine_rot.json()["items"] == []

                # Bob's 6th join attempt hits 5/actor/15min throttle (429).
                j_throttled = await cli.post(
                    "/v1/join-requests",
                    headers={**bob_hdr, "Idempotency-Key": str(uuid4())},
                    json={"name": "café squad", "password": secret_1},
                )
                assert j_throttled.status_code == 429

                # Old secret rejected; new secret accepted (Dave).
                j_old = await cli.post(
                    "/v1/join-requests",
                    headers={**dave_hdr, "Idempotency-Key": str(uuid4())},
                    json={"name": "café squad", "password": secret_1},
                )
                assert j_old.status_code == 401
                j_new = await cli.post(
                    "/v1/join-requests",
                    headers={**dave_hdr, "Idempotency-Key": str(uuid4())},
                    json={"name": "café squad", "password": secret_2},
                )
                assert j_new.status_code == 201

                # 8. Blocked user cannot join circle.
                blk_resp = await cli.put(f"/v1/blocks/{carol_id}", headers=alice_hdr)
                assert blk_resp.status_code == 200
                j_blocked = await cli.post(
                    "/v1/join-requests",
                    headers={**carol_hdr, "Idempotency-Key": str(uuid4())},
                    json={"name": "café squad", "password": secret_2},
                )
                assert j_blocked.status_code == 401

                # 9. Circle report resolver: member can report (202), non-member denied (404).
                rep_member = await cli.post(
                    "/v1/reports",
                    headers={**alice_hdr, "Idempotency-Key": str(uuid4())},
                    json={"kind": "circle", "target_id": circle_id, "reason": "circle safety"},
                )
                assert rep_member.status_code == 202
                rep_nonmember = await cli.post(
                    "/v1/reports",
                    headers={**bob_hdr, "Idempotency-Key": str(uuid4())},
                    json={"kind": "circle", "target_id": circle_id, "reason": "circle safety"},
                )
                assert rep_nonmember.status_code == 404

                # 10. Direct api role table access blocked by FORCE RLS & REVOKE.
                api_db: Database = app.state.database
                with pytest.raises(DBAPIError):
                    async with api_db.transaction() as s:
                        await s.execute(text("SELECT count(*) FROM circles.circles"))
