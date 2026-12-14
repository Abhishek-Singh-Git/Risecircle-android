"""Live PostgreSQL + Redis + FastAPI tests for S51 human reviews & timeout settlement."""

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
from app.domains.challenges.resolution.service import settle_due_reviews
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


def test_resolution_live(monkeypatch: pytest.MonkeyPatch) -> None:
    with asyncio.Runner(loop_factory=asyncio.SelectorEventLoop) as runner:
        runner.run(_exercise_resolution_live(monkeypatch))


async def _exercise_resolution_live(monkeypatch: pytest.MonkeyPatch) -> None:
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
    monkeypatch.setenv("JWT_PUBLIC_KEYS", json.dumps({"test-s51": pub}))
    monkeypatch.setenv("JWT_ACTIVE_KID", "test-s51")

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
        circle_id, ch_id = uuid4(), uuid4()
        a1_id, a2_id = uuid4(), uuid4()
        i1_id, asset1_id, sub1_id = uuid4(), uuid4(), uuid4()
        i2_id, asset2_id, sub2_id = uuid4(), uuid4(), uuid4()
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
                    "VALUES (%s, 'Review Circle', 'review circle', 6, %s, 'h')",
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
                    "VALUES (%s, %s, %s, 'Review proof', %s, 'manual_proof')",
                    (ch_id, circle_id, rev_id, now + timedelta(days=1)),
                )
                for aid, pid, iid, asset_id, sub_id, sub_at in (
                    (a1_id, p1_id, i1_id, asset1_id, sub1_id, now),
                    (a2_id, p2_id, i2_id, asset2_id, sub2_id, now - timedelta(hours=13)),
                ):
                    admin.execute("SELECT set_config('rise.scope', 'worker:challenges', true)")
                    admin.execute(
                        "INSERT INTO challenges.challenge_attempts "
                        "(id, challenge_id, circle_id, participant_id, reviewer_id, "
                        "mode, state, version, deadline) "
                        "VALUES (%s, %s, %s, %s, %s, 'manual_proof', 'waiting_review', 3, %s)",
                        (aid, ch_id, circle_id, pid, rev_id, now + timedelta(days=1)),
                    )
                    admin.execute("SELECT set_config('rise.scope', 'worker:media', true)")
                    admin.execute(
                        "INSERT INTO media.media_intents "
                        "(id, owner_id, attempt_id, object_key, kind, mime_type, "
                        "byte_length, sha256_hex, state, expires_at) "
                        "VALUES (%s, %s, %s, %s, 'image', 'image/jpeg', 64, %s, 'ready', %s)",
                        (iid, pid, aid, f"q/{iid}", "c" * 64, now + timedelta(minutes=15)),
                    )
                    admin.execute(
                        "INSERT INTO media.media_assets "
                        "(id, intent_id, owner_id, attempt_id, sanitized_key, mime_type, "
                        "byte_length, width, height, sha256_hex, expires_at, attached_at) "
                        "VALUES (%s, %s, %s, %s, %s, 'image/jpeg', 64, 32, 32, %s, %s, %s)",
                        (
                            asset_id,
                            iid,
                            pid,
                            aid,
                            f"s/{asset_id}",
                            "c" * 64,
                            now + timedelta(minutes=15),
                            sub_at,
                        ),
                    )
                    admin.execute("SELECT set_config('rise.scope', 'worker:challenges', true)")
                    admin.execute(
                        "INSERT INTO challenges.submissions "
                        "(id, attempt_id, asset_id, participant_id, reviewer_id, "
                        "submitted_at, review_due_at) "
                        "VALUES (%s, %s, %s, %s, %s, %s, %s)",
                        (sub_id, aid, asset_id, pid, rev_id, sub_at, sub_at + timedelta(hours=12)),
                    )

        app = create_app()
        keys = JwtKeySet.from_env()
        rev_hdr = {"Authorization": f"Bearer {keys.issue_access(rev_id, s_rev)[0]}"}

        async with (
            app.router.lifespan_context(app),
            AsyncClient(transport=ASGITransport(app=app), base_url="http://localhost") as cli,
        ):
            # 1. Vote before confirmed view -> 409
            r_noview = await cli.post(
                f"/v1/attempts/{a1_id}/review",
                headers=rev_hdr,
                json={"verdict": "pass", "expected_version": 3},
            )
            assert r_noview.status_code == 409

            # Confirm view for a1
            worker_db = Database("worker")
            try:
                async with worker_db.transaction() as session:
                    await session.execute(
                        text("SELECT set_config('rise.scope', 'worker:media', true)")
                    )
                    await session.execute(
                        text(
                            "INSERT INTO media.view_grants "
                            "(id, jti, sid, asset_id, attempt_id, reviewer_id, "
                            "opaque_token, expires_at, claimed_at, confirmed_at) "
                            "VALUES (:id, :jti, :sid, :asset, :aid, :rev, :tok, :exp, :now, :now)"
                        ),
                        {
                            "id": uuid4(),
                            "jti": uuid4(),
                            "sid": s_rev,
                            "asset": asset1_id,
                            "aid": a1_id,
                            "rev": rev_id,
                            "tok": f"tok-{uuid4()}",
                            "exp": now + timedelta(seconds=60),
                            "now": now,
                        },
                    )
            finally:
                await worker_db.engine.dispose()

            # 2. Human pass vote after confirmed view -> 200 passed (human_review)
            r_pass = await cli.post(
                f"/v1/attempts/{a1_id}/review",
                headers=rev_hdr,
                json={"verdict": "pass", "expected_version": 3},
            )
            assert r_pass.status_code == 200
            assert r_pass.json()["outcome"] == "passed"
            assert r_pass.json()["source"] == "human_review"

            # 3. Late vote on a2 (>=12h elapsed) settles as unreviewed_pass (never human-verified!)
            r_late = await cli.post(
                f"/v1/attempts/{a2_id}/review",
                headers=rev_hdr,
                json={"verdict": "pass", "expected_version": 3},
            )
            assert r_late.status_code == 200
            assert r_late.json()["outcome"] == "unreviewed_pass"
            assert r_late.json()["source"] == "review_timeout"

            # 4. Due job is idempotent (0 left to settle)
            worker_db2 = Database("worker")
            try:
                assert await settle_due_reviews(worker_db2, now=now) == 0
            finally:
                await worker_db2.engine.dispose()
