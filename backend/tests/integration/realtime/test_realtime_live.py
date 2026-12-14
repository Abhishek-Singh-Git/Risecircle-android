"""Live two-replica ASGI + PostgreSQL + Redis tests for S24 realtime and REST sync."""

from __future__ import annotations

import asyncio
import json
import secrets
import time
from pathlib import Path
from uuid import uuid4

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

from app.adapters.redis.pubsub import LiveEventHint, publish_live_hint
from app.adapters.redis.windows import connect
from app.core.config import Environment
from app.core.db.runtime import Database
from app.core.security.jwt import JwtKeySet
from app.domains.sync.service import append_stream_change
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


def test_realtime_two_replicas_and_sync_live(monkeypatch: pytest.MonkeyPatch) -> None:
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
    monkeypatch.setenv("JWT_PUBLIC_KEYS", json.dumps({"s24-kid": pub}))
    monkeypatch.setenv("JWT_ACTIVE_KID", "s24-kid")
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
        command.upgrade(cfg, "s24_001")
        monkeypatch.delenv("DB_MIGRATOR_PASSWORD", raising=False)

        p1, p2 = uuid4(), uuid4()
        s1, s2 = uuid4(), uuid4()
        c1, c_other = uuid4(), uuid4()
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
            for pid, sid in ((p1, s1), (p2, s2)):
                owner_conn.execute(
                    "INSERT INTO identity.principals(id, kind, state, created_at, activated_at) "
                    "VALUES (%s, 'user', 'active', clock_timestamp(), clock_timestamp())",
                    (pid,),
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
                ") VALUES (%s, 'Alpha', 'alpha', 8, %s, 'hash1')",
                (c1, p1),
            )
            owner_conn.execute(
                "INSERT INTO circles.membership_periods("
                "id, circle_id, principal_id, role, joined_at"
                ") VALUES (%s, %s, %s, 'leader', clock_timestamp() - interval '1 hour')",
                (uuid4(), c1, p1),
            )
            owner_conn.execute(
                "INSERT INTO circles.circles("
                "id, name_display, name_normalized, capacity, leader_id, invite_secret_hash"
                ") VALUES (%s, 'Other', 'other', 8, %s, 'hash2')",
                (c_other, p2),
            )
            owner_conn.execute(
                "INSERT INTO circles.membership_periods("
                "id, circle_id, principal_id, role, joined_at"
                ") VALUES (%s, %s, %s, 'leader', clock_timestamp() - interval '1 hour')",
                (uuid4(), c_other, p2),
            )

        tok1, _ = keys.issue_access(p1, s1)
        tok2, _ = keys.issue_access(p2, s2)

        app1 = create_app()
        app2 = create_app()

        async def _append_and_publish(
            stream_id: object,
            event_id: object,
            kind: str,
        ) -> int:
            worker_db = Database("worker")
            try:
                async with worker_db.transaction() as session:
                    seq = await append_stream_change(
                        session,
                        stream_type="circle",
                        stream_id=stream_id,  # type: ignore[arg-type]
                        event_id=event_id,  # type: ignore[arg-type]
                        event_kind=kind,
                        resource_id=event_id,  # type: ignore[arg-type]
                        actor_id=None,
                        payload={"message_id": str(event_id)},
                    )
            finally:
                await worker_db.engine.dispose()
            pub_redis = connect(Environment.TEST)
            try:
                await publish_live_hint(
                    pub_redis,
                    LiveEventHint(
                        stream_type="circle",
                        stream_id=str(stream_id),
                        seq=seq,
                        event_id=str(event_id),
                        kind=kind,
                    ),
                )
            finally:
                await pub_redis.aclose()
            return seq

        prev_policy = asyncio.get_event_loop_policy()
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
        try:
            with TestClient(app1) as cli1, TestClient(app2):
                # 1. Reject token in URL query string.
                with pytest.raises(WebSocketDisconnect) as exc_url:
                    with cli1.websocket_connect(f"/v1/events?token={tok1}"):
                        pass
                assert exc_url.value.code == 4401

                # 2. Reject missing auth header.
                with pytest.raises(WebSocketDisconnect) as exc_noauth:
                    with cli1.websocket_connect("/v1/events"):
                        pass
                assert exc_noauth.value.code == 4401

                # 3. Connect p1 to replica 1, subscribe to c1, publish via replica 2!
                with cli1.websocket_connect(
                    "/v1/events",
                    headers={"Authorization": f"Bearer {tok1}"},
                ) as ws1:
                    ws1.send_json({"type": "subscribe", "streams": [f"circle:{c1}"]})
                    sub_ack = ws1.receive_json()
                    assert sub_ack == {
                        "type": "subscribed",
                        "stream": f"circle:{c1}",
                        "head_seq": 0,
                    }

                    ws1.send_json({"type": "ping"})
                    assert ws1.receive_json() == {"type": "pong"}

                    ev1 = uuid4()
                    with asyncio.Runner(loop_factory=asyncio.SelectorEventLoop) as runner:
                        seq1 = runner.run(_append_and_publish(c1, ev1, "chat.message.created"))
                    assert seq1 == 1
                    hint_msg = ws1.receive_json()
                    assert hint_msg == {
                        "type": "hint",
                        "stream": f"circle:{c1}",
                        "seq": 1,
                        "event_id": str(ev1),
                        "kind": "chat.message.created",
                    }

                    # 4. Revoke p1 membership, publish second change -> replica 1 closes with 4403!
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
                            (c1, p1),
                        )
                    ev2 = uuid4()
                    with asyncio.Runner(loop_factory=asyncio.SelectorEventLoop) as runner:
                        runner.run(_append_and_publish(c1, ev2, "chat.message.created"))
                    with pytest.raises(WebSocketDisconnect) as exc_revoked:
                        ws1.receive_json()
                    assert exc_revoked.value.code == 4403
        finally:
            asyncio.set_event_loop_policy(prev_policy)

        # 5. REST /v1/sync: p1 is now denied (403) on circle c1, allowed for p2 on c_other.
        app3 = create_app()
        ev_c2 = uuid4()
        with asyncio.Runner(loop_factory=asyncio.SelectorEventLoop) as runner:
            runner.run(_append_and_publish(c_other, ev_c2, "chat.message.created"))

            async def _check_sync() -> None:
                async with (
                    app3.router.lifespan_context(app3),
                    httpx.AsyncClient(
                        transport=httpx.ASGITransport(app=app3),
                        base_url="http://testserver",
                    ) as http_cli,
                ):
                    denied = await http_cli.get(
                        f"/v1/sync?stream=circle:{c1}&cursor=0",
                        headers={"Authorization": f"Bearer {tok1}"},
                    )
                    assert denied.status_code == 403

                    ok_sync = await http_cli.get(
                        f"/v1/sync?stream=circle:{c_other}&cursor=0",
                        headers={"Authorization": f"Bearer {tok2}"},
                    )
                    assert ok_sync.status_code == 200
                    body = ok_sync.json()
                    assert body["snapshot_required"] is False
                    assert body["head_seq"] == 1
                    assert len(body["changes"]) == 1
                    assert body["changes"][0]["event_id"] == str(ev_c2)
                    assert body["next_cursor"] == 1

                    gap_sync = await http_cli.get(
                        f"/v1/sync?stream=circle:{c_other}&cursor=99",
                        headers={"Authorization": f"Bearer {tok2}"},
                    )
                    assert gap_sync.status_code == 200
                    assert gap_sync.json()["snapshot_required"] is True

            runner.run(_check_sync())
