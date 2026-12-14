"""Live PostgreSQL + Redis + FastAPI integration tests for S25 circle chat and reactions."""

from __future__ import annotations

import asyncio
import json
import secrets
import time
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


def test_chat_and_reactions_live(monkeypatch: pytest.MonkeyPatch) -> None:
    with asyncio.Runner(loop_factory=asyncio.SelectorEventLoop) as runner:
        runner.run(_exercise_chat(monkeypatch))


async def _exercise_chat(monkeypatch: pytest.MonkeyPatch) -> None:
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
    monkeypatch.setenv("JWT_PUBLIC_KEYS", json.dumps({"s25-kid": pub}))
    monkeypatch.setenv("JWT_ACTIVE_KID", "s25-kid")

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
        command.upgrade(cfg, "s25_001")
        monkeypatch.delenv("DB_MIGRATOR_PASSWORD", raising=False)

        alice, bob, eve = uuid4(), uuid4(), uuid4()
        s_alice, s_bob, s_eve = uuid4(), uuid4(), uuid4()
        c1, c2 = uuid4(), uuid4()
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
            for pid, sid, email, name in (
                (alice, s_alice, "alice-c@example.com", "Alice"),
                (bob, s_bob, "bob-c@example.com", "Bob"),
                (eve, s_eve, "eve-c@example.com", "Eve"),
            ):
                owner_conn.execute(
                    "INSERT INTO identity.principals(id, kind, state, created_at, activated_at) "
                    "VALUES (%s, 'user', 'active', clock_timestamp(), clock_timestamp())",
                    (pid,),
                )
                owner_conn.execute(
                    "INSERT INTO identity.users("
                    "principal_id, email_normalized, password_hash, display_name, zone, "
                    "adult_confirmed, version, created_at, updated_at"
                    ") VALUES ("
                    "%s, %s, 'hash', %s, 'UTC', true, 1, clock_timestamp(), clock_timestamp())",
                    (pid, email, name),
                )
                owner_conn.execute(
                    "INSERT INTO sessions.sessions("
                    "id, principal_id, family_id, device_id, created_at, expires_at, last_seen_at"
                    ") VALUES (%s, %s, %s, 'dev', clock_timestamp(), "
                    "clock_timestamp() + interval '1 day', clock_timestamp())",
                    (sid, pid, uuid4()),
                )

            owner_conn.execute(
                "INSERT INTO circles.circles("
                "id, name_display, name_normalized, capacity, leader_id, invite_secret_hash"
                ") VALUES (%s, 'Circle One', 'circle one', 8, %s, 'h1')",
                (c1, alice),
            )
            owner_conn.execute(
                "INSERT INTO circles.membership_periods("
                "id, circle_id, principal_id, role, joined_at"
                ") VALUES (%s, %s, %s, 'leader', clock_timestamp() - interval '10 minutes')",
                (uuid4(), c1, alice),
            )
            owner_conn.execute(
                "INSERT INTO circles.circles("
                "id, name_display, name_normalized, capacity, leader_id, invite_secret_hash"
                ") VALUES (%s, 'Circle Two', 'circle two', 8, %s, 'h2')",
                (c2, alice),
            )
            owner_conn.execute(
                "INSERT INTO circles.membership_periods("
                "id, circle_id, principal_id, role, joined_at"
                ") VALUES (%s, %s, %s, 'leader', clock_timestamp() - interval '10 minutes')",
                (uuid4(), c2, alice),
            )

        h_alice = {"Authorization": f"Bearer {keys.issue_access(alice, s_alice)[0]}"}
        h_bob = {"Authorization": f"Bearer {keys.issue_access(bob, s_bob)[0]}"}
        h_eve = {"Authorization": f"Bearer {keys.issue_access(eve, s_eve)[0]}"}

        app = create_app()
        async with (
            app.router.lifespan_context(app),
            AsyncClient(transport=ASGITransport(app=app), base_url="http://localhost") as cli,
        ):
            # 1. Alice sends message m1; duplicate client_uuid is idempotent; cross-circle is 409.
            cu1 = str(uuid4())
            r1 = await cli.post(
                f"/v1/circles/{c1}/messages",
                headers=h_alice,
                json={"text": "Hello before Bob joins", "client_uuid": cu1},
            )
            assert r1.status_code == 201
            m1_id = r1.json()["id"]

            r1_dup = await cli.post(
                f"/v1/circles/{c1}/messages",
                headers=h_alice,
                json={"text": "Hello before Bob joins", "client_uuid": cu1},
            )
            assert r1_dup.status_code == 201
            assert r1_dup.json()["id"] == m1_id

            r1_conflict = await cli.post(
                f"/v1/circles/{c2}/messages",
                headers=h_alice,
                json={"text": "Wrong circle", "client_uuid": cu1},
            )
            assert r1_conflict.status_code == 409

            # 2. Eve (non-member) gets 403.
            assert (await cli.get(f"/v1/circles/{c1}/messages", headers=h_eve)).status_code == 403

            # 3. Bob joins c1 AFTER m1 -> Bob does NOT see m1!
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
                    "INSERT INTO circles.membership_periods("
                    "id, circle_id, principal_id, role, joined_at"
                    ") VALUES (%s, %s, %s, 'member', clock_timestamp())",
                    (uuid4(), c1, bob),
                )

            bob_list_1 = await cli.get(f"/v1/circles/{c1}/messages", headers=h_bob)
            assert bob_list_1.status_code == 200
            assert bob_list_1.json()["items"] == []

            # 4. Alice sends m2 -> Bob sees m2, reacts with heart then updates to clap.
            r2 = await cli.post(
                f"/v1/circles/{c1}/messages",
                headers=h_alice,
                json={"text": "Welcome Bob!", "client_uuid": str(uuid4())},
            )
            assert r2.status_code == 201
            m2_id = r2.json()["id"]

            bob_list_2 = await cli.get(f"/v1/circles/{c1}/messages", headers=h_bob)
            assert len(bob_list_2.json()["items"]) == 1
            assert bob_list_2.json()["items"][0]["id"] == m2_id

            react1 = await cli.put(
                f"/v1/messages/{m2_id}/reaction",
                headers=h_bob,
                json={"kind": "heart"},
            )
            assert react1.status_code == 200
            assert react1.json()["reactions"] == {"heart": 1, "clap": 0, "thumbs_up": 0}
            assert react1.json()["my_reaction"] == "heart"

            react2 = await cli.put(
                f"/v1/messages/{m2_id}/reaction",
                headers=h_bob,
                json={"kind": "clap"},
            )
            assert react2.status_code == 200
            assert react2.json()["reactions"] == {"heart": 0, "clap": 1, "thumbs_up": 0}

            # 5. Bob reports m2 by ID (safety target resolver).
            rep = await cli.post(
                "/v1/reports",
                headers={**h_bob, "Idempotency-Key": str(uuid4())},
                json={
                    "kind": "message",
                    "target_id": m2_id,
                    "reason": "harassment",
                },
            )
            assert rep.status_code in {201, 202}

            # 6. Alice deletes m2 -> 204, reactions cleared, body NULL, tombstone recorded.
            del_resp = await cli.delete(f"/v1/messages/{m2_id}", headers=h_alice)
            assert del_resp.status_code == 204

            bob_list_3 = await cli.get(f"/v1/circles/{c1}/messages", headers=h_bob)
            assert bob_list_3.json()["items"] == []

            with psycopg.connect(
                host="127.0.0.1",
                port=db_port,
                user="postgres",
                password=secret,
                dbname="rise_test",
            ) as owner_conn:
                owner_conn.execute("SET ROLE rise_owner")
                row = owner_conn.execute(
                    "SELECT body, deleted_at FROM chat.messages WHERE id = %s",
                    (m2_id,),
                ).fetchone()
                assert row is not None and row[0] is None and row[1] is not None
                rcnt = owner_conn.execute(
                    "SELECT COUNT(*) FROM chat.reactions WHERE message_id = %s",
                    (m2_id,),
                ).fetchone()
                assert rcnt is not None and rcnt[0] == 0
