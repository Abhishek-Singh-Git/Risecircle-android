"""Live PostgreSQL + Redis + FastAPI integration tests for S49 one-time viewing & hard purge."""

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
from app.jobs.purge.processor import run_media_purge_sweep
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


def test_media_view_and_purge_live(monkeypatch: pytest.MonkeyPatch) -> None:
    with asyncio.Runner(loop_factory=asyncio.SelectorEventLoop) as runner:
        runner.run(_exercise_media_view_live(monkeypatch))


async def _exercise_media_view_live(monkeypatch: pytest.MonkeyPatch) -> None:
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
    monkeypatch.setenv("JWT_PUBLIC_KEYS", json.dumps({"test-s49": pub}))
    monkeypatch.setenv("JWT_ACTIVE_KID", "test-s49")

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

        rev_id, p1_id = uuid4(), uuid4()
        s_rev, s_p1 = uuid4(), uuid4()
        circle_id, ch_id, att_id = uuid4(), uuid4(), uuid4()
        intent_id, asset_id, sub_id = uuid4(), uuid4(), uuid4()
        sanitized_key = f"sanitized/{p1_id}/{att_id}/{asset_id}"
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
                for uid, sid in ((rev_id, s_rev), (p1_id, s_p1)):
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
                    "VALUES (%s, 'View Circle', 'view circle', 6, %s, 'h')",
                    (circle_id, rev_id),
                )
                admin.execute(
                    "INSERT INTO circles.membership_periods "
                    "(id, circle_id, principal_id, role, joined_at) "
                    "VALUES (%s, %s, %s, 'leader', clock_timestamp() - interval '1 hour'), "
                    "(%s, %s, %s, 'member', clock_timestamp() - interval '1 hour')",
                    (uuid4(), circle_id, rev_id, uuid4(), circle_id, p1_id),
                )
                admin.execute("SELECT set_config('rise.scope', 'worker:challenges', true)")
                admin.execute(
                    "INSERT INTO challenges.challenges "
                    "(id, circle_id, creator_id, conditions, deadline, mode) "
                    "VALUES (%s, %s, %s, 'One-time proof', %s, 'manual_proof')",
                    (ch_id, circle_id, rev_id, now + timedelta(days=1)),
                )
                admin.execute(
                    "INSERT INTO challenges.challenge_attempts "
                    "(id, challenge_id, circle_id, participant_id, reviewer_id, "
                    "mode, state, version, deadline) "
                    "VALUES (%s, %s, %s, %s, %s, 'manual_proof', 'waiting_review', 3, %s)",
                    (att_id, ch_id, circle_id, p1_id, rev_id, now + timedelta(days=1)),
                )
                admin.execute("SELECT set_config('rise.scope', 'worker:media', true)")
                admin.execute(
                    "INSERT INTO media.media_intents "
                    "(id, owner_id, attempt_id, object_key, kind, mime_type, "
                    "byte_length, sha256_hex, state, expires_at) "
                    "VALUES (%s, %s, %s, %s, 'image', 'image/jpeg', 64, %s, 'ready', %s)",
                    (
                        intent_id,
                        p1_id,
                        att_id,
                        f"quarantine/{p1_id}/{att_id}/{intent_id}",
                        "b" * 64,
                        now + timedelta(minutes=15),
                    ),
                )
                admin.execute(
                    "INSERT INTO media.media_assets "
                    "(id, intent_id, owner_id, attempt_id, sanitized_key, mime_type, "
                    "byte_length, width, height, sha256_hex, expires_at, attached_at) "
                    "VALUES (%s, %s, %s, %s, %s, 'image/jpeg', 64, 32, 32, %s, %s, %s)",
                    (
                        asset_id,
                        intent_id,
                        p1_id,
                        att_id,
                        sanitized_key,
                        "b" * 64,
                        now + timedelta(minutes=15),
                        now,
                    ),
                )
                admin.execute("SELECT set_config('rise.scope', 'worker:challenges', true)")
                admin.execute(
                    "INSERT INTO challenges.submissions "
                    "(id, attempt_id, asset_id, participant_id, "
                    "reviewer_id, submitted_at, review_due_at) "
                    "VALUES (%s, %s, %s, %s, %s, %s, %s)",
                    (sub_id, att_id, asset_id, p1_id, rev_id, now, now + timedelta(hours=12)),
                )

        app = create_app()
        keys = JwtKeySet.from_env()
        rev_hdr = {"Authorization": f"Bearer {keys.issue_access(rev_id, s_rev)[0]}"}
        p1_hdr = {"Authorization": f"Bearer {keys.issue_access(p1_id, s_p1)[0]}"}
        proof_bytes = b"\xff\xd8\xff\xe0clean-proof-bytes"

        async with (
            app.router.lifespan_context(app),
            AsyncClient(transport=ASGITransport(app=app), base_url="http://localhost") as cli,
        ):
            app.state.storage.put_sanitized_bytes(
                key=sanitized_key, data=proof_bytes, content_type="image/jpeg"
            )

            # 1. Participant cannot mint reviewer view grant (403)
            r_forb = await cli.post(f"/v1/attempts/{att_id}/view-grants", headers=p1_hdr)
            assert r_forb.status_code == 403

            # 2. Reviewer mints single-use grant
            r_grant = await cli.post(f"/v1/attempts/{att_id}/view-grants", headers=rev_hdr)
            assert r_grant.status_code == 201
            grant_id = r_grant.json()["grant_id"]
            path = r_grant.json()["path"]

            # 3. Range header rejected (403)
            r_range = await cli.get(path, headers={**rev_hdr, "Range": "bytes=0-10"})
            assert r_range.status_code == 403

            # 4. First GET streams sanitized bytes with no-store
            r_get1 = await cli.get(path, headers=rev_hdr)
            assert r_get1.status_code == 200
            assert r_get1.content == proof_bytes
            assert "no-store" in r_get1.headers["cache-control"]

            # 5. Second GET returns 410 Gone (spent)
            r_get2 = await cli.get(path, headers=rev_hdr)
            assert r_get2.status_code == 410

            # 6. Second grant after claim returns 410 Gone
            r_grant2 = await cli.post(f"/v1/attempts/{att_id}/view-grants", headers=rev_hdr)
            assert r_grant2.status_code == 410

            # 7. Confirm first-frame render -> 204 and hard purges storage + records receipt
            r_conf = await cli.post(f"/v1/views/{grant_id}/confirm", headers=rev_hdr)
            assert r_conf.status_code == 204
            assert app.state.storage.head_object(key=sanitized_key) is None

            worker_db = Database("worker")
            try:
                assert await run_media_purge_sweep(worker_db, app.state.storage, now=now) == 0
                async with worker_db.transaction() as session:
                    await session.execute(
                        text("SELECT set_config('rise.scope', 'worker:media', true)")
                    )
                    comp = (
                        await session.execute(
                            text(
                                "SELECT completed_at FROM media.purge_receipts "
                                "WHERE asset_id = :aid"
                            ),
                            {"aid": asset_id},
                        )
                    ).scalar_one()
                    assert comp is not None
            finally:
                await worker_db.engine.dispose()
