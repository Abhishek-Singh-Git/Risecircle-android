"""Live PostgreSQL + Redis + FastAPI integration tests for S44 challenges & transitions."""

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
from sqlalchemy import text
from testcontainers.core.container import DockerContainer

from app.core.db.runtime import Database
from app.core.outbox.events import Event
from app.core.security.jwt import JwtKeySet
from app.jobs.challenges.processor import challenge_lifecycle_effect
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


def test_challenges_lifecycle_live(monkeypatch: pytest.MonkeyPatch) -> None:
    with asyncio.Runner(loop_factory=asyncio.SelectorEventLoop) as runner:
        runner.run(_exercise_challenges_live(monkeypatch))


async def _exercise_challenges_live(monkeypatch: pytest.MonkeyPatch) -> None:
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
    monkeypatch.setenv("JWT_PUBLIC_KEYS", json.dumps({"test-s44": pub_pem}))
    monkeypatch.setenv("JWT_ACTIVE_KID", "test-s44")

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

            creator_id = uuid4()
            p1_id = uuid4()
            p2_id = uuid4()
            circle_id = uuid4()
            goal_id = uuid4()
            s_cr = uuid4()
            s_p1 = uuid4()
            s_p2 = uuid4()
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
                for pid, sid in ((creator_id, s_cr), (p1_id, s_p1), (p2_id, s_p2)):
                    owner_conn.execute(
                        "INSERT INTO identity.principals"
                        "(id, kind, state, created_at, activated_at) "
                        "VALUES (%s, 'user', 'active', clock_timestamp(), clock_timestamp())",
                        (pid,),
                    )
                    owner_conn.execute(
                        "INSERT INTO profile.zone_periods"
                        "(id, principal_id, zone, effective_from, week_key) "
                        "VALUES (%s, %s, 'UTC', '2026-01-01T00:00:00Z', '2026-W50')",
                        (uuid4(), pid),
                    )
                    owner_conn.execute(
                        "INSERT INTO sessions.sessions"
                        "(id, principal_id, family_id, device_id, created_at, expires_at, "
                        "last_seen_at) VALUES (%s, %s, %s, 'dev', clock_timestamp(), "
                        "clock_timestamp() + interval '1 day', clock_timestamp())",
                        (sid, pid, uuid4()),
                    )
                owner_conn.execute(
                    "INSERT INTO circles.circles"
                    "(id, name_display, name_normalized, capacity, leader_id, invite_secret_hash) "
                    "VALUES (%s, 'Challenge Circle', 'challenge circle', 8, %s, 'h')",
                    (circle_id, creator_id),
                )
                owner_conn.execute(
                    "INSERT INTO circles.membership_periods"
                    "(id, circle_id, principal_id, role, joined_at) "
                    "VALUES (%s, %s, %s, 'leader', clock_timestamp() - interval '1 hour'), "
                    "(%s, %s, %s, 'member', clock_timestamp() - interval '1 hour'), "
                    "(%s, %s, %s, 'member', clock_timestamp() - interval '1 hour')",
                    (
                        uuid4(),
                        circle_id,
                        creator_id,
                        uuid4(),
                        circle_id,
                        p1_id,
                        uuid4(),
                        circle_id,
                        p2_id,
                    ),
                )
                owner_conn.execute("SELECT set_config('rise.actor', %s, true)", (str(p1_id),))
                owner_conn.execute(
                    "INSERT INTO goals.goals "
                    "(id, owner_id, title, unit, created_local_date) "
                    "VALUES (%s, %s, 'Run 30 min', 'minutes', %s)",
                    (goal_id, p1_id, now.date()),
                )

            app = create_app()
            keys = JwtKeySet.from_env()
            cr_hdr = {"Authorization": f"Bearer {keys.issue_access(creator_id, s_cr)[0]}"}
            p1_hdr = {"Authorization": f"Bearer {keys.issue_access(p1_id, s_p1)[0]}"}
            p2_hdr = {"Authorization": f"Bearer {keys.issue_access(p2_id, s_p2)[0]}"}
            dl = (now + timedelta(days=2)).isoformat()

            async with (
                app.router.lifespan_context(app),
                AsyncClient(transport=ASGITransport(app=app), base_url="http://localhost") as cli,
            ):
                # 1. Self-review forbidden (403); invalid mode combo rejected (422)
                r_self = await cli.post(
                    f"/v1/circles/{circle_id}/challenges",
                    headers=cr_hdr,
                    json={
                        "conditions": "Run 5km daily",
                        "deadline": dl,
                        "participant_ids": [str(creator_id)],
                        "mode": "manual_proof",
                    },
                )
                assert r_self.status_code == 403

                r_bad_mode = await cli.post(
                    f"/v1/circles/{circle_id}/challenges",
                    headers=cr_hdr,
                    json={
                        "conditions": "Run 5km daily",
                        "deadline": dl,
                        "participant_ids": [str(p1_id)],
                        "mode": "manual_proof",
                        "log_rule": {"required_unit": "km", "target_amount": 5},
                    },
                )
                assert r_bad_mode.status_code == 422

                # 2. Create log_rule challenge with p1 and p2
                r_ch = await cli.post(
                    f"/v1/circles/{circle_id}/challenges",
                    headers=cr_hdr,
                    json={
                        "conditions": "Run 30 min",
                        "stakes": "Winner picks Friday movie",
                        "deadline": dl,
                        "participant_ids": [str(p1_id), str(p2_id)],
                        "mode": "log_rule",
                        "log_rule": {"required_unit": "minutes", "target_amount": 30},
                    },
                )
                assert r_ch.status_code == 201
                attempts = {a["participant_id"]: a["attempt_id"] for a in r_ch.json()["attempts"]}
                a1 = attempts[str(p1_id)]
                a2 = attempts[str(p2_id)]

                for invitation in r_ch.json()["attempts"]:
                    assert invitation["required_unit"] == "minutes"
                    assert invitation["target_amount"] == 30
                    assert invitation["bound_goal_id"] is None

                pending = await cli.get("/v1/me/challenges?view=pending", headers=p1_hdr)
                assert pending.status_code == 200
                mine = next(
                    a
                    for c in pending.json()["challenges"]
                    for a in c["attempts"]
                    if a["attempt_id"] == a1
                )
                assert (mine["required_unit"], mine["target_amount"]) == ("minutes", 30)

                # 3. p1 accepts with owned goal; p2 declines (terminal)
                acc1 = await cli.post(
                    f"/v1/attempts/{a1}/decision",
                    headers=p1_hdr,
                    json={"choice": "accept", "goal_id": str(goal_id)},
                )
                assert acc1.status_code == 200
                assert acc1.json()["state"] == "accepted"
                assert acc1.json()["bound_goal_id"] == str(goal_id)

                dec2 = await cli.post(
                    f"/v1/attempts/{a2}/decision",
                    headers=p2_hdr,
                    json={"choice": "decline"},
                )
                assert dec2.status_code == 200
                assert dec2.json()["state"] == "declined"

                # Terminal re-entry rejected (409)
                dec2_again = await cli.post(
                    f"/v1/attempts/{a2}/decision",
                    headers=p2_hdr,
                    json={"choice": "accept", "goal_id": str(goal_id)},
                )
                assert dec2_again.status_code == 409

                # 4. Reviewer reads a1 -> private bound_goal_id is NOT disclosed (None)
                rev_read = await cli.get(f"/v1/attempts/{a1}", headers=cr_hdr)
                assert rev_read.status_code == 200
                assert rev_read.json()["state"] == "accepted"
                assert rev_read.json()["bound_goal_id"] is None

                for response in (acc1, dec2, rev_read):
                    assert response.json()["required_unit"] == "minutes"
                    assert response.json()["target_amount"] == 30
                listing = await cli.get("/v1/me/challenges", headers=cr_hdr)
                assert listing.status_code == 200
                reviewed = next(
                    a
                    for c in listing.json()["challenges"]
                    for a in c["attempts"]
                    if a["attempt_id"] == a1
                )
                assert reviewed["bound_goal_id"] is None
                assert (reviewed["required_unit"], reviewed["target_amount"]) == ("minutes", 30)

                # 5. Membership revocation voids p1's active attempt
                worker_db = Database("worker")
                try:
                    async with worker_db.transaction() as session:
                        await session.execute(
                            text("SELECT set_config('rise.scope', 'worker:challenges', true)")
                        )
                        await challenge_lifecycle_effect(
                            session,
                            Event(
                                event_id=uuid4(),
                                stream=circle_id,
                                seq=1,
                                version=1,
                                kind="circles.membership.revoked",
                                resource_id=p1_id,
                                occurred_at=now,
                            ),
                        )
                finally:
                    await worker_db.engine.dispose()

                after_void = await cli.get(f"/v1/attempts/{a1}", headers=p1_hdr)
                assert after_void.status_code == 200
                assert after_void.json()["state"] == "voided"
