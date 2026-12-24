"""Live PostgreSQL + Redis + FastAPI integration tests for S48 proof attachment & review clock."""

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
        .public_bytes(
            serialization.Encoding.PEM,
            serialization.PublicFormat.SubjectPublicKeyInfo,
        )
        .decode()
    )
    return priv, pub


def test_submissions_live(monkeypatch: pytest.MonkeyPatch) -> None:
    with asyncio.Runner(loop_factory=asyncio.SelectorEventLoop) as runner:
        runner.run(_exercise_submissions_live(monkeypatch))


async def _exercise_submissions_live(monkeypatch: pytest.MonkeyPatch) -> None:
    priv, pub = _rsa_pem_pair()
    secret = secrets.token_hex(32)
    redis_secret = secrets.token_hex(32)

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
    monkeypatch.setenv("JWT_PRIVATE_KEY", priv)
    monkeypatch.setenv("JWT_PUBLIC_KEYS", json.dumps({"test-s48": pub}))
    monkeypatch.setenv("JWT_ACTIVE_KID", "test-s48")

    pg_box = DockerContainer("postgres:17.6-bookworm").with_exposed_ports(5432)
    pg_box.with_env("POSTGRES_PASSWORD", secret).with_env("POSTGRES_DB", "rise_test")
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

        rev_id, p1_id, p2_id = uuid4(), uuid4(), uuid4()
        s_rev, s_p1, s_p2 = uuid4(), uuid4(), uuid4()
        circle_id = uuid4()
        ch_id, a1_id, a2_id = uuid4(), uuid4(), uuid4()
        intent1_id, asset1_id = uuid4(), uuid4()
        intent2_id, asset2_id = uuid4(), uuid4()
        now = datetime.now(UTC)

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
            command.check(cfg)
            monkeypatch.delenv("DB_MIGRATOR_PASSWORD", raising=False)

            with admin.transaction():
                admin.execute("SET LOCAL ROLE rise_owner")
                for uid, sid in ((rev_id, s_rev), (p1_id, s_p1), (p2_id, s_p2)):
                    admin.execute(
                        "INSERT INTO identity.principals "
                        "(id, kind, state, created_at, activated_at) "
                        "VALUES (%s, 'user', 'active', clock_timestamp(), clock_timestamp())",
                        (uid,),
                    )
                    admin.execute(
                        "INSERT INTO sessions.sessions "
                        "(id, principal_id, family_id, device_id, created_at, expires_at, "
                        "last_seen_at) VALUES (%s, %s, %s, 'dev', clock_timestamp(), "
                        "clock_timestamp() + interval '1 day', clock_timestamp())",
                        (sid, uid, uuid4()),
                    )
                admin.execute(
                    "INSERT INTO circles.circles "
                    "(id, name_display, name_normalized, capacity, leader_id, invite_secret_hash) "
                    "VALUES (%s, 'Submit Circle', 'submit circle', 6, %s, 'h')",
                    (circle_id, rev_id),
                )
                admin.execute(
                    "INSERT INTO circles.membership_periods "
                    "(id, circle_id, principal_id, role, joined_at) "
                    "VALUES (%s, %s, %s, 'leader', clock_timestamp() - interval '1 hour'), "
                    "(%s, %s, %s, 'member', clock_timestamp() - interval '1 hour'), "
                    "(%s, %s, %s, 'member', clock_timestamp() - interval '1 hour')",
                    (
                        uuid4(),
                        circle_id,
                        rev_id,
                        uuid4(),
                        circle_id,
                        p1_id,
                        uuid4(),
                        circle_id,
                        p2_id,
                    ),
                )
                admin.execute("SELECT set_config('rise.scope', 'worker:challenges', true)")
                admin.execute(
                    "INSERT INTO challenges.challenges "
                    "(id, circle_id, creator_id, conditions, deadline, mode) "
                    "VALUES (%s, %s, %s, 'Submit clean photo', %s, 'manual_proof')",
                    (ch_id, circle_id, rev_id, now + timedelta(days=1)),
                )
                for aid, pid in ((a1_id, p1_id), (a2_id, p2_id)):
                    admin.execute(
                        "INSERT INTO challenges.challenge_attempts "
                        "(id, challenge_id, circle_id, participant_id, reviewer_id, "
                        "mode, state, version, deadline) "
                        "VALUES (%s, %s, %s, %s, %s, 'manual_proof', 'accepted', 2, %s)",
                        (aid, ch_id, circle_id, pid, rev_id, now + timedelta(days=1)),
                    )
                admin.execute("SELECT set_config('rise.scope', 'worker:media', true)")
                for iid, asset_id, owner, aid in (
                    (intent1_id, asset1_id, p1_id, a1_id),
                    (intent2_id, asset2_id, p2_id, a2_id),
                ):
                    admin.execute(
                        "INSERT INTO media.media_intents "
                        "(id, owner_id, attempt_id, object_key, kind, mime_type, "
                        "byte_length, sha256_hex, state, expires_at) "
                        "VALUES (%s, %s, %s, %s, 'image', 'image/jpeg', 128, %s, 'ready', %s)",
                        (
                            iid,
                            owner,
                            aid,
                            f"quarantine/{owner}/{aid}/{iid}",
                            "a" * 64,
                            now + timedelta(minutes=15),
                        ),
                    )
                    admin.execute(
                        "INSERT INTO media.media_assets "
                        "(id, intent_id, owner_id, attempt_id, sanitized_key, mime_type, "
                        "byte_length, width, height, sha256_hex, expires_at) "
                        "VALUES (%s, %s, %s, %s, %s, 'image/jpeg', 128, 64, 64, %s, %s)",
                        (
                            asset_id,
                            iid,
                            owner,
                            aid,
                            f"sanitized/{owner}/{aid}/{asset_id}",
                            "a" * 64,
                            now + timedelta(minutes=15),
                        ),
                    )

        app = create_app()
        keys = JwtKeySet.from_env()
        p1_hdr = {"Authorization": f"Bearer {keys.issue_access(p1_id, s_p1)[0]}"}
        rev_hdr = {"Authorization": f"Bearer {keys.issue_access(rev_id, s_rev)[0]}"}

        async with (
            app.router.lifespan_context(app),
            AsyncClient(transport=ASGITransport(app=app), base_url="http://localhost") as cli,
        ):
            # 1. Submitting another user's asset rejected (409)
            r_wrong = await cli.post(
                f"/v1/attempts/{a1_id}/submit",
                headers=p1_hdr,
                json={"asset_id": str(asset2_id)},
            )
            assert r_wrong.status_code == 409

            # A stale asset row alone does not establish readiness. A rejected
            # transaction must leave it unconsumed for a subsequent valid submit.
            worker = Database("worker")
            try:
                async with worker.transaction() as session:
                    await session.execute(
                        text("SELECT set_config('rise.scope', 'worker:media', true)")
                    )
                    await session.execute(
                        text("UPDATE media.media_intents SET state = 'validating' WHERE id = :id"),
                        {"id": intent1_id},
                    )
                    await session.execute(
                        text("UPDATE media.media_assets SET expires_at = now() WHERE id = :id"),
                        {"id": asset2_id},
                    )
                p2_hdr = {"Authorization": f"Bearer {keys.issue_access(p2_id, s_p2)[0]}"}
                for aid, iid, asset, hdr in (
                    (a1_id, intent1_id, asset1_id, p1_hdr),
                    (a2_id, intent2_id, asset2_id, p2_hdr),
                ):
                    status = await cli.get(f"/v1/uploads/{iid}", headers=hdr)
                    assert status.status_code == 200
                    assert status.json()["asset_id"] is None
                    denied = await cli.post(
                        f"/v1/attempts/{aid}/submit", headers=hdr, json={"asset_id": str(asset)}
                    )
                    assert denied.status_code == 409
                async with worker.transaction() as session:
                    await session.execute(
                        text("SELECT set_config('rise.scope', 'worker:media', true)")
                    )
                    await session.execute(
                        text("UPDATE media.media_intents SET state = 'ready' WHERE id = :id"),
                        {"id": intent1_id},
                    )
                ready = await cli.get(f"/v1/uploads/{intent1_id}", headers=p1_hdr)
                assert ready.json()["asset_id"] == str(asset1_id)
            finally:
                await worker.engine.dispose()

            # 2. Valid submit -> waiting_review with exact +12h review_due_at
            r_sub = await cli.post(
                f"/v1/attempts/{a1_id}/submit",
                headers=p1_hdr,
                json={"asset_id": str(asset1_id)},
            )
            assert r_sub.status_code == 200
            body = r_sub.json()
            assert body["state"] == "waiting_review"
            sub_at = datetime.fromisoformat(body["submitted_at"])
            due_at = datetime.fromisoformat(body["review_due_at"])
            assert due_at - sub_at == timedelta(hours=12)

            # 3. Double submit rejected (409)
            r_dup = await cli.post(
                f"/v1/attempts/{a1_id}/submit",
                headers=p1_hdr,
                json={"asset_id": str(asset1_id)},
            )
            assert r_dup.status_code == 409

            # 4. Reviewer reads attempt -> waiting_review without media key
            r_rev = await cli.get(f"/v1/attempts/{a1_id}", headers=rev_hdr)
            assert r_rev.status_code == 200
            assert r_rev.json()["state"] == "waiting_review"
            assert "sanitized_key" not in r_rev.json()
