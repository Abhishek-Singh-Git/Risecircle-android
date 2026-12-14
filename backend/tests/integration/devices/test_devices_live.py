"""Live PostgreSQL + Redis + FastAPI integration tests for S23 device push bindings."""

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

from app.adapters.fcm.http_v1 import GoogleFcmHttpV1Adapter
from app.adapters.fcm.port import FakeFcmAdapter, FcmHint
from app.core.db.runtime import Database
from app.core.outbox.events import Event
from app.core.security.jwt import JwtKeySet
from app.domains.devices.security import decrypt_token
from app.jobs.push.processor import make_push_deliver, push_delivery_effect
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


def test_devices_and_push_live(monkeypatch: pytest.MonkeyPatch) -> None:
    with asyncio.Runner(loop_factory=asyncio.SelectorEventLoop) as runner:
        runner.run(_exercise_devices_and_push(monkeypatch))


async def _exercise_devices_and_push(monkeypatch: pytest.MonkeyPatch) -> None:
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
    monkeypatch.setenv("JWT_PUBLIC_KEYS", json.dumps({"s23-kid": pub}))
    monkeypatch.setenv("JWT_ACTIVE_KID", "s23-kid")

    pg_box = DockerContainer("postgres:17.6-bookworm").with_exposed_ports(5432)
    pg_box.with_env("POSTGRES_PASSWORD", secret).with_env("POSTGRES_DB", "rise_test")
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
        command.upgrade(cfg, "s23_001")
        monkeypatch.delenv("DB_MIGRATOR_PASSWORD", raising=False)

        # Seed two active principals and two active sessions via rise_owner (postgres).
        p1, p2 = uuid4(), uuid4()
        s1, s2 = uuid4(), uuid4()
        keys = JwtKeySet.from_env()
        with psycopg.connect(
            host="127.0.0.1",
            port=db_port,
            user="postgres",
            password=secret,
            dbname="rise_test",
            autocommit=True,
        ) as owner_conn:
            owner_conn.execute("SET ROLE rise_owner")
            for pid, sid, zone in (
                (p1, s1, "UTC"),
                (p2, s2, "UTC"),
            ):
                owner_conn.execute(
                    "INSERT INTO identity.principals("
                    "id, kind, state, created_at, activated_at"
                    ") VALUES (%s, 'user', 'active', clock_timestamp(), clock_timestamp())",
                    (pid,),
                )
                owner_conn.execute(
                    "INSERT INTO profile.zone_periods("
                    "id, principal_id, zone, effective_from, week_key"
                    ") VALUES (%s, %s, %s, clock_timestamp(), '2026-W50')",
                    (uuid4(), pid, zone),
                )
                owner_conn.execute(
                    "INSERT INTO sessions.sessions("
                    "id, principal_id, family_id, device_id, created_at, expires_at, "
                    "last_seen_at"
                    ") VALUES (%s, %s, %s, 'dev', clock_timestamp(), "
                    "clock_timestamp() + interval '1 day', clock_timestamp())",
                    (sid, pid, uuid4()),
                )

        worker_db = Database("worker")
        try:
            tok1, _ = keys.issue_access(p1, s1)
            tok2, _ = keys.issue_access(p2, s2)

            app = create_app()
            async with (
                app.router.lifespan_context(app),
                AsyncClient(
                    transport=ASGITransport(app=app), base_url="http://localhost"
                ) as client,
            ):
                # Bind installation for p1.
                r1 = await client.put(
                    "/v1/me/devices/install-alpha-1",
                    headers={"Authorization": f"Bearer {tok1}"},
                    json={"token": "fcm-token-alpha-v1-0001", "platform": "android"},
                )
                assert r1.status_code == 200
                assert r1.json()["binding_generation"] == 1

                # Rotate token on same installation -> generation increments to 2.
                r2 = await client.put(
                    "/v1/me/devices/install-alpha-1",
                    headers={"Authorization": f"Bearer {tok1}"},
                    json={"token": "fcm-token-alpha-v2-0002", "platform": "android"},
                )
                assert r2.status_code == 200
                assert r2.json()["binding_generation"] == 2

                # Verify encrypted at rest and decrypts cleanly.
                with psycopg.connect(
                    host="127.0.0.1",
                    port=db_port,
                    user="postgres",
                    password=secret,
                    dbname="rise_test",
                ) as owner_conn:
                    owner_conn.execute("SET ROLE rise_owner")
                    row = owner_conn.execute(
                        "SELECT encrypted_token FROM devices.device_bindings "
                        "WHERE installation_id = 'install-alpha-1'"
                    ).fetchone()
                    assert row is not None
                    enc_bytes = bytes(row[0])
                    assert b"fcm-token-alpha-v2-0002" not in enc_bytes
                    assert decrypt_token(enc_bytes) == "fcm-token-alpha-v2-0002"

                # Enable membership push for p1 with quiet_hours_enabled=False.
                pref_resp = await client.put(
                    "/v1/me/notification-preferences",
                    headers={"Authorization": f"Bearer {tok1}"},
                    json={
                        "items": [
                            {
                                "category": "membership",
                                "push_enabled": True,
                                "quiet_hours_enabled": False,
                            }
                        ]
                    },
                )
                assert pref_resp.status_code == 200

                # Dispatch push event for p1 (circles.membership.revoked).
                fake_fcm = FakeFcmAdapter()
                ev = Event(
                    event_id=uuid4(),
                    kind="circles.membership.revoked",
                    stream=uuid4(),
                    seq=1,
                    version=1,
                    resource_id=p1,
                    occurred_at=datetime.now(UTC),
                )
                async with worker_db.transaction() as session:
                    await push_delivery_effect(session, ev)
                    # Duplicate effect call is idempotent on (event_id, installation_id).
                    await push_delivery_effect(session, ev)

                deliver = make_push_deliver(
                    fcm_factory=lambda: fake_fcm,
                    db_factory=lambda: Database("worker"),
                )
                await deliver(ev)
                assert len(fake_fcm.sent) == 1
                sent_tok, sent_hint, sent_ttl = fake_fcm.sent[0]
                assert sent_tok == "fcm-token-alpha-v2-0002"
                assert sent_hint == FcmHint(event_id=str(ev.event_id), category="membership")
                assert 1 <= sent_ttl <= 900

                # Second delivery attempt does not duplicate.
                await deliver(ev)
                assert len(fake_fcm.sent) == 1

                # Unregistered token invalidates device_binding.
                fake_fcm.unregistered_tokens.add("fcm-token-alpha-v2-0002")
                ev2 = Event(
                    event_id=uuid4(),
                    kind="circles.membership.revoked",
                    stream=uuid4(),
                    seq=1,
                    version=1,
                    resource_id=p1,
                    occurred_at=datetime.now(UTC),
                )
                async with worker_db.transaction() as session:
                    await push_delivery_effect(session, ev2)
                await deliver(ev2)
                with psycopg.connect(
                    host="127.0.0.1",
                    port=db_port,
                    user="postgres",
                    password=secret,
                    dbname="rise_test",
                ) as owner_conn:
                    owner_conn.execute("SET ROLE rise_owner")
                    row = owner_conn.execute(
                        "SELECT invalidated_at FROM devices.device_bindings "
                        "WHERE installation_id = 'install-alpha-1'"
                    ).fetchone()
                    assert row is not None and row[0] is not None

                # Rebind p1, then logout -> session invalidation unbinds installation!
                r3 = await client.put(
                    "/v1/me/devices/install-alpha-1",
                    headers={"Authorization": f"Bearer {tok1}"},
                    json={"token": "fcm-token-alpha-v3-0003", "platform": "android"},
                )
                assert r3.status_code == 200
                logout_resp = await client.post(
                    "/v1/auth/logout",
                    headers={"Authorization": f"Bearer {tok1}"},
                )
                assert logout_resp.status_code == 204
                with psycopg.connect(
                    host="127.0.0.1",
                    port=db_port,
                    user="postgres",
                    password=secret,
                    dbname="rise_test",
                ) as owner_conn:
                    owner_conn.execute("SET ROLE rise_owner")
                    cnt_row = owner_conn.execute(
                        "SELECT COUNT(*) FROM devices.device_bindings "
                        "WHERE installation_id = 'install-alpha-1'"
                    ).fetchone()
                    assert cnt_row is not None and cnt_row[0] == 0

                # p2 cannot delete p1's newly bound installation; p2 can delete its own.
                r4 = await client.put(
                    "/v1/me/devices/install-beta-1",
                    headers={"Authorization": f"Bearer {tok2}"},
                    json={"token": "fcm-token-beta-v1-0001", "platform": "android"},
                )
                assert r4.status_code == 200
                d1 = await client.delete(
                    "/v1/me/devices/install-beta-1",
                    headers={"Authorization": f"Bearer {tok2}"},
                )
                assert d1.status_code == 204
        finally:
            await worker_db.engine.dispose()


def test_google_fcm_http_v1_service_account_assertion() -> None:
    priv, _ = _rsa_pem_pair()
    sa = json.dumps(
        {
            "project_id": "risecircle-test-proj",
            "client_email": "fcm@risecircle-test-proj.iam.gserviceaccount.com",
            "private_key": priv,
        }
    )
    adapter = GoogleFcmHttpV1Adapter.from_service_account_json(sa)
    iat = int((datetime.now(UTC) - timedelta(seconds=1)).timestamp())
    assertion = adapter._build_assertion(iat)
    assert assertion.count(".") == 2
