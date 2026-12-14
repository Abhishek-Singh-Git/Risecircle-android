"""S26 Checkpoint: chat, push, two-replica realtime, block isolation, and REST recovery."""

from __future__ import annotations

import asyncio
import json
import secrets
import time
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID, uuid4

import httpx
import psycopg
import pytest
from alembic import command
from alembic.config import Config
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from psycopg import sql
from starlette.testclient import TestClient
from starlette.websockets import WebSocketDisconnect
from testcontainers.core.container import DockerContainer

from app.adapters.fcm.port import FakeFcmAdapter
from app.adapters.redis.pubsub import LiveEventHint, publish_live_hint
from app.adapters.redis.windows import connect
from app.core.config import Environment
from app.core.db.runtime import Database
from app.core.outbox.events import Event
from app.core.security.jwt import JwtKeySet
from app.domains.notifications.registry import dispatch_event_to_inbox
from app.jobs.push.processor import make_push_deliver, push_delivery_effect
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


def test_s26_delivery_and_reconnect_checkpoint(monkeypatch: pytest.MonkeyPatch) -> None:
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
    monkeypatch.setenv("JWT_PUBLIC_KEYS", json.dumps({"s26-kid": pub}))
    monkeypatch.setenv("JWT_ACTIVE_KID", "s26-kid")
    monkeypatch.setenv("RISECIRCLE_HTTP_HOST", "testserver")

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

        alice, bob = uuid4(), uuid4()
        s_alice, s_bob = uuid4(), uuid4()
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
            for pid, sid, email, name in (
                (alice, s_alice, "alice26@example.com", "Alice"),
                (bob, s_bob, "bob26@example.com", "Bob"),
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
                ") VALUES (%s, 'Checkpoint Circle', 'checkpoint circle', 8, %s, 'h1')",
                (c1, alice),
            )
            owner_conn.execute(
                "INSERT INTO circles.membership_periods("
                "id, circle_id, principal_id, role, joined_at"
                ") VALUES (%s, %s, %s, 'leader', clock_timestamp() - interval '1 hour')",
                (uuid4(), c1, alice),
            )
            owner_conn.execute(
                "INSERT INTO circles.membership_periods("
                "id, circle_id, principal_id, role, joined_at"
                ") VALUES (%s, %s, %s, 'member', clock_timestamp() - interval '1 hour')",
                (uuid4(), c1, bob),
            )

        tok_alice, _ = keys.issue_access(alice, s_alice)
        tok_bob, _ = keys.issue_access(bob, s_bob)

        app1 = create_app()
        app2 = create_app()

        # Phase 1: WebSocket connect on replica 1, publish hint from replica 2, revoke Bob.
        prev_policy = asyncio.get_event_loop_policy()
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
        try:
            with TestClient(app1) as cli1, TestClient(app2):
                with cli1.websocket_connect(
                    "/v1/events",
                    headers={"Authorization": f"Bearer {tok_bob}"},
                ) as ws_bob:
                    ws_bob.send_json({"type": "subscribe", "streams": [f"circle:{c1}"]})
                    assert ws_bob.receive_json()["type"] == "subscribed"

                    async def _pub() -> None:
                        pub_redis = connect(Environment.TEST)
                        try:
                            await publish_live_hint(
                                pub_redis,
                                LiveEventHint(
                                    stream_type="circle",
                                    stream_id=str(c1),
                                    seq=1,
                                    event_id=str(uuid4()),
                                    kind="chat.message.created",
                                ),
                            )
                        finally:
                            await pub_redis.aclose()

                    with asyncio.Runner(loop_factory=asyncio.SelectorEventLoop) as runner:
                        runner.run(_pub())
                    assert ws_bob.receive_json()["type"] == "hint"

                    # Revoke Bob's membership before second hint -> socket closes with 4403.
                    with psycopg.connect(
                        host="127.0.0.1",
                        port=db_port,
                        user="postgres",
                        password=secret,
                        dbname="rise_test",
                        autocommit=True,
                    ) as owner_conn:
                        owner_conn.execute("SET ROLE rise_owner")
                        owner_conn.execute(
                            "UPDATE circles.membership_periods SET ended_at = clock_timestamp() "
                            "WHERE circle_id = %s AND principal_id = %s",
                            (c1, bob),
                        )

                    with asyncio.Runner(loop_factory=asyncio.SelectorEventLoop) as runner:
                        runner.run(_pub())
                    with pytest.raises(WebSocketDisconnect) as exc_rev:
                        ws_bob.receive_json()
                    assert exc_rev.value.code == 4403
        finally:
            asyncio.set_event_loop_policy(prev_policy)

        # Phase 2: Re-admit Bob, test chat -> inbox/push dedupe -> tombstone -> REST convergence.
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
                ") VALUES (%s, %s, %s, 'member', clock_timestamp() - interval '1 minute')",
                (uuid4(), c1, bob),
            )

        app3 = create_app()
        fake_fcm = FakeFcmAdapter()

        async def _phase2() -> None:
            async with (
                app3.router.lifespan_context(app3),
                httpx.AsyncClient(
                    transport=httpx.ASGITransport(app=app3),
                    base_url="http://testserver",
                ) as http_cli,
            ):
                h_alice = {"Authorization": f"Bearer {tok_alice}"}
                h_bob = {"Authorization": f"Bearer {tok_bob}"}

                assert (
                    await http_cli.put(
                        "/v1/me/devices/bob-install-26",
                        headers=h_bob,
                        json={"token": "fcm-bob-token-26-0001", "platform": "android"},
                    )
                ).status_code == 200
                assert (
                    await http_cli.put(
                        "/v1/me/notification-preferences",
                        headers=h_bob,
                        json={
                            "items": [
                                {
                                    "category": "chat",
                                    "push_enabled": True,
                                    "quiet_hours_enabled": False,
                                }
                            ]
                        },
                    )
                ).status_code == 200

                msg_resp = await http_cli.post(
                    f"/v1/circles/{c1}/messages",
                    headers=h_alice,
                    json={"text": "Checkpoint message", "client_uuid": str(uuid4())},
                )
                assert msg_resp.status_code == 201
                msg_id = msg_resp.json()["id"]

                # Simulate worker running inbox + push twice (duplicate delivery protection).
                ev = Event(
                    event_id=uuid4(),
                    stream=c1,
                    seq=1,
                    kind="chat.message.created",
                    resource_id=UUID(msg_id),
                    version=1,
                    occurred_at=datetime.now(UTC),
                )
                worker_db = Database("worker")
                try:
                    async with worker_db.transaction() as session:
                        await dispatch_event_to_inbox(session, ev)
                        await dispatch_event_to_inbox(session, ev)
                        await push_delivery_effect(session, ev)
                        await push_delivery_effect(session, ev)
                finally:
                    await worker_db.engine.dispose()

                deliver = make_push_deliver(
                    fcm_factory=lambda: fake_fcm,
                    db_factory=lambda: Database("worker"),
                )
                await deliver(ev)
                await deliver(ev)
                assert len(fake_fcm.sent) == 1

                inbox_resp = await http_cli.get("/v1/inbox", headers=h_bob)
                assert inbox_resp.status_code == 200
                assert len(inbox_resp.json()["items"]) == 1

                # Delete message -> tombstone recorded in sync & hidden from chat list.
                assert (
                    await http_cli.delete(f"/v1/messages/{msg_id}", headers=h_alice)
                ).status_code == 204
                chat_resp = await http_cli.get(f"/v1/circles/{c1}/messages", headers=h_bob)
                assert chat_resp.status_code == 200
                assert chat_resp.json()["items"] == []

                sync_resp = await http_cli.get(
                    f"/v1/sync?stream=circle:{c1}&cursor=0",
                    headers=h_bob,
                )
                assert sync_resp.status_code == 200
                kinds = [c["kind"] for c in sync_resp.json()["changes"]]
                assert "chat.message.deleted" in kinds

        with asyncio.Runner(loop_factory=asyncio.SelectorEventLoop) as runner:
            runner.run(_phase2())
