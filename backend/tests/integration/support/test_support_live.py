"""Live PostgreSQL + Redis + FastAPI integration tests for S37 bounded nudges & reminders."""

from __future__ import annotations

import asyncio
import json
import secrets
import time
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import psycopg
import pytest
from alembic import command
from alembic.config import Config
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import HTTPException
from httpx import ASGITransport, AsyncClient
from psycopg import sql
from sqlalchemy import text
from testcontainers.core.container import DockerContainer

from app.core.db.runtime import Database
from app.core.outbox.events import Event
from app.core.security.context import Actor, scoped
from app.core.security.jwt import JwtKeySet
from app.domains.support.service import send_partner_alert, send_system_reminder
from app.jobs.notifications.processor import notification_delivery_effect
from app.jobs.notifications.support_sync import support_revocation_effect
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


def test_support_bounded_nudges_live(monkeypatch: pytest.MonkeyPatch) -> None:
    with asyncio.Runner(loop_factory=asyncio.SelectorEventLoop) as runner:
        runner.run(_exercise_support_live(monkeypatch))


async def _exercise_support_live(monkeypatch: pytest.MonkeyPatch) -> None:
    secret = secrets.token_hex(32)
    redis_secret = secrets.token_hex(32)
    priv_pem, pub_pem = _rsa_pem_pair()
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
    monkeypatch.setenv("JWT_PRIVATE_KEY", priv_pem)
    monkeypatch.setenv("JWT_PUBLIC_KEYS", json.dumps({"test-s37": pub_pem}))
    monkeypatch.setenv("JWT_ACTIVE_KID", "test-s37")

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

        with admin:
            admin.execute((ROOT / "ops/compose/bootstrap.sql").read_text())
            for role in ("api", "worker", "restricted_admin", "migrator"):
                password = secrets.token_hex(32)
                monkeypatch.setenv("DB_" + role.upper() + "_PASSWORD", password)
                admin.execute(
                    sql.SQL("ALTER ROLE {} PASSWORD {}").format(
                        sql.Identifier(role), sql.Literal(password)
                    )
                )

            cfg = Config(str(ROOT / "backend" / "alembic.ini"))
            cfg.set_main_option("script_location", str(ROOT / "backend" / "migrations"))
            command.upgrade(cfg, "head")
            command.check(cfg)
            monkeypatch.delenv("DB_MIGRATOR_PASSWORD", raising=False)

            doer_id = uuid4()
            doer2_id = uuid4()
            h1_id = uuid4()
            h2_id = uuid4()
            h3_id = uuid4()
            h4_id = uuid4()
            c1_id = uuid4()
            c2_id = uuid4()
            c3_id = uuid4()
            c4_id = uuid4()
            k1_id = uuid4()
            k2_id = uuid4()
            k3_id = uuid4()
            k4_id = uuid4()
            s_doer = uuid4()
            s_doer2 = uuid4()
            s_h1 = uuid4()
            s_h2 = uuid4()
            s_h3 = uuid4()
            s_h4 = uuid4()
            now = datetime.now(UTC)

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
                # Pick a zone whose current hour is 14:00 (outside 22:00-08:00 quiet hours)
                offset_hours = (14 - now.hour) % 24
                # Use UTC if already daytime (08..21), else Etc/GMT+...
                zone = "UTC" if 8 <= now.hour < 22 else f"Etc/GMT-{offset_hours}"
                if offset_hours > 12:
                    zone = f"Etc/GMT+{24 - offset_hours}"

                for pid, sid in (
                    (doer_id, s_doer),
                    (doer2_id, s_doer2),
                    (h1_id, s_h1),
                    (h2_id, s_h2),
                    (h3_id, s_h3),
                    (h4_id, s_h4),
                ):
                    owner_conn.execute(
                        "INSERT INTO identity.principals"
                        "(id, kind, state, created_at, activated_at) "
                        "VALUES (%s, 'user', 'active', clock_timestamp(), clock_timestamp())",
                        (pid,),
                    )
                    owner_conn.execute(
                        "INSERT INTO profile.zone_periods"
                        "(id, principal_id, zone, effective_from, week_key) "
                        "VALUES (%s, %s, %s, '2026-01-01T00:00:00Z', '2026-W50')",
                        (uuid4(), pid, zone),
                    )
                    owner_conn.execute(
                        "INSERT INTO sessions.sessions"
                        "(id, principal_id, family_id, device_id, created_at, expires_at, "
                        "last_seen_at) VALUES (%s, %s, %s, 'dev', clock_timestamp(), "
                        "clock_timestamp() + interval '1 day', clock_timestamp())",
                        (sid, pid, uuid4()),
                    )

                for idx, (cid, did, hid, kid) in enumerate(
                    (
                        (c1_id, doer_id, h1_id, k1_id),
                        (c2_id, doer_id, h2_id, k2_id),
                        (c3_id, doer2_id, h3_id, k3_id),
                        (c4_id, doer2_id, h4_id, k4_id),
                    ),
                    start=1,
                ):
                    owner_conn.execute(
                        "INSERT INTO circles.circles"
                        "(id, name_display, name_normalized, capacity, leader_id, "
                        "invite_secret_hash) VALUES (%s, %s, %s, 8, %s, 'h')",
                        (cid, f"Support Circle {idx}", f"support circle {idx}", did),
                    )
                    owner_conn.execute(
                        "INSERT INTO circles.membership_periods"
                        "(id, circle_id, principal_id, role, joined_at) "
                        "VALUES (%s, %s, %s, 'leader', clock_timestamp() - interval '1 hour'), "
                        "(%s, %s, %s, 'member', clock_timestamp() - interval '1 hour')",
                        (uuid4(), cid, did, uuid4(), cid, hid),
                    )
                    owner_conn.execute(
                        "INSERT INTO consent.contracts "
                        "(id, circle_id, doer_id, helper_id, current_version, state, expires_at) "
                        "VALUES (%s, %s, %s, %s, 1, 'active', "
                        "clock_timestamp() + interval '7 days')",
                        (kid, cid, did, hid),
                    )
                    owner_conn.execute(
                        "INSERT INTO consent.contract_versions "
                        "(id, contract_id, version, conditions, expires_at, state, decided_at) "
                        "VALUES (%s, %s, 1, '{}'::jsonb, clock_timestamp() + interval '7 days', "
                        "'active', clock_timestamp())",
                        (uuid4(), kid),
                    )
                    owner_conn.execute(
                        "INSERT INTO consent.contract_scopes "
                        "(contract_id, version, scope, enabled) "
                        "VALUES (%s, 1, 'nudge', true), (%s, 1, 'partner_alert', true)",
                        (kid, kid),
                    )

            app = create_app()
            keys = JwtKeySet.from_env()
            h1_hdr = {"Authorization": f"Bearer {keys.issue_access(h1_id, s_h1)[0]}"}
            h2_hdr = {"Authorization": f"Bearer {keys.issue_access(h2_id, s_h2)[0]}"}
            h3_hdr = {"Authorization": f"Bearer {keys.issue_access(h3_id, s_h3)[0]}"}
            h4_hdr = {"Authorization": f"Bearer {keys.issue_access(h4_id, s_h4)[0]}"}
            doer_hdr = {"Authorization": f"Bearer {keys.issue_access(doer_id, s_doer)[0]}"}
            doer2_hdr = {"Authorization": f"Bearer {keys.issue_access(doer2_id, s_doer2)[0]}"}

            async with (
                app.router.lifespan_context(app),
                AsyncClient(
                    transport=ASGITransport(app=app), base_url="http://localhost"
                ) as client,
            ):
                # 1. Send nudge + idempotent replay (same effect_id -> no double debit)
                eid1 = str(uuid4())
                r1 = await client.post(
                    f"/v1/contracts/{k1_id}/nudges",
                    json={"message": "Stay focused!", "version": 1, "effect_id": eid1},
                    headers=h1_hdr,
                )
                assert r1.status_code == 201, r1.text
                assert r1.json()["remaining_target_daily"] == 2

                r1_dup = await client.post(
                    f"/v1/contracts/{k1_id}/nudges",
                    json={"message": "Stay focused!", "version": 1, "effect_id": eid1},
                    headers=h1_hdr,
                )
                assert r1_dup.status_code == 201

                # 2. Two circles nudge up to doer cap (3/day); 4th returns 429 + Retry-After
                r2 = await client.post(
                    f"/v1/contracts/{k2_id}/nudges",
                    json={"message": "Circle 2 nudge", "version": 1},
                    headers=h2_hdr,
                )
                assert r2.status_code == 201
                assert r2.json()["remaining_target_daily"] == 1

                r3 = await client.post(
                    f"/v1/contracts/{k1_id}/nudges",
                    json={"message": "Third nudge", "version": 1},
                    headers=h1_hdr,
                )
                assert r3.status_code == 201
                assert r3.json()["remaining_target_daily"] == 0

                r4 = await client.post(
                    f"/v1/contracts/{k2_id}/nudges",
                    json={"message": "Over cap", "version": 1},
                    headers=h2_hdr,
                )
                assert r4.status_code == 429
                assert "Retry-After" in r4.headers

                # 3. Wrong version returns 409; self/non-helper returns 403
                r_ver = await client.post(
                    f"/v1/contracts/{k1_id}/nudges",
                    json={"message": "Stale ver", "version": 99},
                    headers=h1_hdr,
                )
                assert r_ver.status_code == 409

                r_self = await client.post(
                    f"/v1/contracts/{k1_id}/nudges",
                    json={"message": "Not helper", "version": 1},
                    headers=doer_hdr,
                )
                assert r_self.status_code == 403

                # 4. Doer lists GET /v1/me/support -> sees 3 nudges, remaining_nudge_receive_today=0
                r_list = await client.get("/v1/me/support", headers=doer_hdr)
                assert r_list.status_code == 200
                body = r_list.json()
                assert len(body["actions"]) == 3
                assert body["remaining_nudge_receive_today"] == 0

                # 5. Internal reminder & partner_alert (requires assignment)
                db: Database = app.state.database
                doer_actor = Actor(subject=doer_id)
                async with scoped(db, doer_actor, "support.internal", c1_id) as session:
                    await send_system_reminder(
                        session,
                        circle_id=c1_id,
                        contract_id=k1_id,
                        target_id=doer_id,
                        message="System reminder",
                        effect_id=uuid4(),
                        now=datetime.now(UTC).replace(hour=14)
                        if 8 <= datetime.now(UTC).hour < 22
                        else datetime.now(UTC),
                    )
                    with pytest.raises(HTTPException) as exc_unassigned:
                        await send_partner_alert(
                            session,
                            circle_id=c1_id,
                            contract_id=k1_id,
                            target_id=doer_id,
                            helper_id=h1_id,
                            message="Partner alert",
                            effect_id=uuid4(),
                            now=datetime.now(UTC),
                        )
                    assert exc_unassigned.value.status_code == 409

                # 6. Block revocation effect hides h1's nudges from doer's support inbox
                worker_db = Database("worker")
                try:
                    async with worker_db.transaction() as session:
                        await session.execute(
                            text("SELECT set_config('rise.scope', 'worker:support', true)")
                        )
                        await support_revocation_effect(
                            session,
                            Event(
                                event_id=uuid4(),
                                stream=doer_id,
                                seq=1,
                                version=1,
                                kind="safety.relationship.blocked",
                                resource_id=h1_id,
                                occurred_at=datetime.now(UTC),
                            ),
                        )
                    r_after_block = await client.get("/v1/me/support", headers=doer_hdr)
                    assert r_after_block.status_code == 200
                    # Only h2's nudge and system reminder remain visible (2 actions from h1 revoked)
                    senders = [a["sender_id"] for a in r_after_block.json()["actions"]]
                    assert str(h1_id) not in senders

                    # 7. Concurrent cap race via asyncio.gather (6 nudges -> 3 x 201, 3 x 429)
                    race_resps = await asyncio.gather(
                        *(
                            client.post(
                                f"/v1/contracts/{k3_id}/nudges",
                                json={"message": f"Race h3 #{i}", "version": 1},
                                headers=h3_hdr,
                            )
                            for i in range(3)
                        ),
                        *(
                            client.post(
                                f"/v1/contracts/{k4_id}/nudges",
                                json={"message": f"Race h4 #{i}", "version": 1},
                                headers=h4_hdr,
                            )
                            for i in range(3)
                        ),
                    )
                    ok_resps = [r for r in race_resps if r.status_code == 201]
                    cap_resps = [r for r in race_resps if r.status_code == 429]
                    assert len(ok_resps) == 3
                    assert len(cap_resps) == 3
                    assert all("Retry-After" in r.headers for r in cap_resps)

                    r_doer2 = await client.get("/v1/me/support", headers=doer2_hdr)
                    assert r_doer2.status_code == 200
                    assert len(r_doer2.json()["actions"]) == 3
                    assert r_doer2.json()["remaining_nudge_receive_today"] == 0

                    # 8. Rollback check: failing target-cap 429 must NOT leak sender daily debit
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
                        owner_conn.execute("SELECT set_config('rise.scope', 'worker:verify', true)")
                        pre_sender = owner_conn.execute(
                            "SELECT count FROM support.daily_counters "
                            "WHERE party_id = %s AND kind = 'nudge_sent'",
                            (h3_id,),
                        ).fetchone()
                        pre_target = owner_conn.execute(
                            "SELECT count, cap FROM support.daily_counters "
                            "WHERE party_id = %s AND kind = 'nudge_received'",
                            (doer2_id,),
                        ).fetchone()
                        pre_contract = owner_conn.execute(
                            "SELECT COALESCE(SUM(count), 0) FROM support.contract_counters "
                            "WHERE contract_id IN (%s, %s)",
                            (k3_id, k4_id),
                        ).fetchone()
                        pre_actions = owner_conn.execute(
                            "SELECT count(*) FROM support.support_actions WHERE target_id = %s",
                            (doer2_id,),
                        ).fetchone()
                        assert pre_target == (3, 3)
                        assert pre_contract == (3,)
                        assert pre_actions == (3,)

                    r_rollback = await client.post(
                        f"/v1/contracts/{k3_id}/nudges",
                        json={"message": "Should roll back sender debit", "version": 1},
                        headers=h3_hdr,
                    )
                    assert r_rollback.status_code == 429
                    assert "Retry-After" in r_rollback.headers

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
                        owner_conn.execute("SELECT set_config('rise.scope', 'worker:verify', true)")
                        post_sender = owner_conn.execute(
                            "SELECT count FROM support.daily_counters "
                            "WHERE party_id = %s AND kind = 'nudge_sent'",
                            (h3_id,),
                        ).fetchone()
                        post_contract = owner_conn.execute(
                            "SELECT COALESCE(SUM(count), 0) FROM support.contract_counters "
                            "WHERE contract_id IN (%s, %s)",
                            (k3_id, k4_id),
                        ).fetchone()
                        post_actions = owner_conn.execute(
                            "SELECT count(*) FROM support.support_actions WHERE target_id = %s",
                            (doer2_id,),
                        ).fetchone()
                        assert post_sender == pre_sender
                        assert post_contract == pre_contract
                        assert post_actions == pre_actions

                    # 9. Stale notification check: revoked/moderated events deliver 0 inbox items;
                    # active unblocked nudge delivers 1 item idempotently
                    import traceback
                    from uuid import UUID

                    r1_action_id = UUID(r1.json()["action_id"])
                    r2_action_id = UUID(r2.json()["action_id"])
                    mod_action_id = UUID(ok_resps[0].json()["action_id"])

                    async with worker_db.transaction() as session:
                        await session.execute(
                            text("SELECT set_config('rise.scope', 'worker:support', true)")
                        )
                        await support_revocation_effect(
                            session,
                            Event(
                                event_id=uuid4(),
                                stream=doer2_id,
                                seq=2,
                                version=1,
                                kind="safety.report.created",
                                resource_id=mod_action_id,
                                occurred_at=datetime.now(UTC),
                            ),
                        )

                    ev_revoked = Event(
                        event_id=uuid4(),
                        stream=k1_id,
                        seq=10,
                        version=1,
                        kind="support.action.sent",
                        resource_id=r1_action_id,
                        occurred_at=datetime.now(UTC),
                    )
                    ev_moderated = Event(
                        event_id=uuid4(),
                        stream=k3_id,
                        seq=11,
                        version=1,
                        kind="support.action.sent",
                        resource_id=mod_action_id,
                        occurred_at=datetime.now(UTC),
                    )
                    ev_active = Event(
                        event_id=uuid4(),
                        stream=k2_id,
                        seq=12,
                        version=1,
                        kind="support.action.sent",
                        resource_id=r2_action_id,
                        occurred_at=datetime.now(UTC),
                    )
                    try:
                        async with worker_db.transaction() as session:
                            await session.execute(
                                text(
                                    "SELECT set_config('rise.scope', 'worker:notifications', true)"
                                )
                            )
                            await notification_delivery_effect(session, ev_revoked)
                            await notification_delivery_effect(session, ev_moderated)
                            await notification_delivery_effect(session, ev_active)
                            await notification_delivery_effect(session, ev_active)
                    except Exception:
                        traceback.print_exc()
                        raise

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
                        revoked_inbox = owner_conn.execute(
                            "SELECT count(*) FROM notifications.inbox_items WHERE target_id = %s",
                            (r1_action_id,),
                        ).fetchone()
                        mod_inbox = owner_conn.execute(
                            "SELECT count(*) FROM notifications.inbox_items WHERE target_id = %s",
                            (mod_action_id,),
                        ).fetchone()
                        active_inbox = owner_conn.execute(
                            "SELECT count(*) FROM notifications.inbox_items WHERE target_id = %s",
                            (r2_action_id,),
                        ).fetchone()
                        assert revoked_inbox == (0,)
                        assert mod_inbox == (0,)
                        assert active_inbox == (1,)
                finally:
                    await worker_db.engine.dispose()
