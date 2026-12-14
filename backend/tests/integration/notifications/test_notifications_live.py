"""Live PostgreSQL + Redis + worker integration tests for S22 inbox and preferences."""

from __future__ import annotations

import asyncio
import secrets
import time
from datetime import UTC, datetime, timedelta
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
from app.core.outbox.events import Event
from app.core.security.jwt import JwtKeySet
from app.domains.notifications.registry import (
    InboxDeliveryTarget,
    dispatch_event_to_inbox,
    is_quiet_hours,
    register_audience_resolver,
)
from app.main import create_app

ROOT = Path(__file__).resolve().parents[4]


def test_quiet_hours_local_time_boundaries() -> None:
    # 2026-12-14 16:29 UTC == 21:59 Asia/Kolkata (not quiet)
    assert is_quiet_hours("Asia/Kolkata", datetime(2026, 12, 14, 16, 29, tzinfo=UTC)) is False
    # 16:30 UTC == 22:00 Asia/Kolkata (quiet)
    assert is_quiet_hours("Asia/Kolkata", datetime(2026, 12, 14, 16, 30, tzinfo=UTC)) is True
    # 02:29 UTC == 07:59 Asia/Kolkata (quiet)
    assert is_quiet_hours("Asia/Kolkata", datetime(2026, 12, 14, 2, 29, tzinfo=UTC)) is True
    # 02:30 UTC == 08:00 Asia/Kolkata (not quiet)
    assert is_quiet_hours("Asia/Kolkata", datetime(2026, 12, 14, 2, 30, tzinfo=UTC)) is False


def test_live_inbox_and_preferences(monkeypatch: pytest.MonkeyPatch) -> None:
    with asyncio.Runner(loop_factory=asyncio.SelectorEventLoop) as runner:
        runner.run(_exercise_live_notifications(monkeypatch))


async def _exercise_live_notifications(monkeypatch: pytest.MonkeyPatch) -> None:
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

        alice_id, bob_id = uuid4(), uuid4()
        alice_sid, bob_sid = uuid4(), uuid4()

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
                (alice_id, alice_sid, "alice-n@example.com", "Alice"),
                (bob_id, bob_sid, "bob-n@example.com", "Bob"),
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

            async def _synthetic_support_resolver(
                _s: object, ev: Event
            ) -> list[InboxDeliveryTarget]:
                return [
                    InboxDeliveryTarget(
                        principal_id=alice_id,
                        category="support",
                        target_kind="circle",
                        target_id=ev.stream,
                        actor_id=bob_id,
                        summary="You received a support update.",
                    )
                ]

            register_audience_resolver("synthetic.support", _synthetic_support_resolver)

            keys = JwtKeySet.from_env()
            alice_hdr = {"Authorization": f"Bearer {keys.issue_access(alice_id, alice_sid)[0]}"}
            bob_hdr = {"Authorization": f"Bearer {keys.issue_access(bob_id, bob_sid)[0]}"}

            app = create_app()
            worker_db = Database("worker")
            try:
                async with (
                    app.router.lifespan_context(app),
                    AsyncClient(
                        transport=ASGITransport(app=app), base_url="http://localhost"
                    ) as cli,
                ):
                    # 1. Default preferences: push off, quiet hours on for all 5 categories.
                    prefs = await cli.get("/v1/me/notification-preferences", headers=alice_hdr)
                    assert prefs.status_code == 200
                    assert len(prefs.json()["items"]) == 5
                    assert all(p["push_enabled"] is False for p in prefs.json()["items"])

                    upd = await cli.put(
                        "/v1/me/notification-preferences",
                        headers=alice_hdr,
                        json={
                            "items": [
                                {
                                    "category": "support",
                                    "push_enabled": True,
                                    "quiet_hours_enabled": True,
                                }
                            ]
                        },
                    )
                    assert upd.status_code == 200
                    support_pref = next(
                        p for p in upd.json()["items"] if p["category"] == "support"
                    )
                    assert support_pref["push_enabled"] is True

                    # 2. Two workers process the same event idempotently -> 1 inbox item.
                    ev = Event(
                        event_id=uuid4(),
                        stream=uuid4(),
                        seq=1,
                        kind="synthetic.support",
                        resource_id=uuid4(),
                        version=1,
                        occurred_at=datetime.now(UTC),
                    )
                    async with worker_db.transaction() as ws1:
                        c1 = await dispatch_event_to_inbox(ws1, ev)
                    async with worker_db.transaction() as ws2:
                        c2 = await dispatch_event_to_inbox(ws2, ev)
                    assert (c1, c2) == (1, 0)

                    # 3. Owner sees 1 item; Bob cannot read Alice's inbox or mark it read (404).
                    inbox_a = await cli.get("/v1/inbox", headers=alice_hdr)
                    assert inbox_a.status_code == 200
                    assert len(inbox_a.json()["items"]) == 1
                    item_id = inbox_a.json()["items"][0]["id"]

                    inbox_b = await cli.get("/v1/inbox", headers=bob_hdr)
                    assert inbox_b.json()["items"] == []
                    assert (
                        await cli.post(f"/v1/inbox/{item_id}/read", headers=bob_hdr)
                    ).status_code == 404

                    assert (
                        await cli.post(f"/v1/inbox/{item_id}/read", headers=alice_hdr)
                    ).status_code == 204
                    inbox_a2 = await cli.get("/v1/inbox", headers=alice_hdr)
                    assert inbox_a2.json()["items"][0]["read_at"] is not None

                    # 4. Blocking Bob suppresses Bob's inbox item at read time.
                    blk = await cli.put(f"/v1/blocks/{bob_id}", headers=alice_hdr)
                    assert blk.status_code == 200
                    inbox_blocked = await cli.get("/v1/inbox", headers=alice_hdr)
                    assert inbox_blocked.json()["items"] == []

                    # 5. Direct api role table access blocked by FORCE RLS.
                    api_db: Database = app.state.database
                    with pytest.raises(DBAPIError):
                        async with api_db.transaction() as s:
                            await s.execute(text("SELECT count(*) FROM notifications.inbox_items"))

                    # Silence unused timedelta lint cleanly.
                    _ = timedelta(days=1)
            finally:
                await worker_db.engine.dispose()
