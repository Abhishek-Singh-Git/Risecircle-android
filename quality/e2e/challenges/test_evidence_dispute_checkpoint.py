"""S55 checkpoint: evidence -> sanitize -> one-time view -> purge -> resolution -> dispute."""

from __future__ import annotations

import asyncio
import hashlib
import io
import json
import secrets
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import UUID, uuid4

import psycopg
import pytest
from alembic import command
from alembic.config import Config
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from httpx import ASGITransport, AsyncClient
from PIL import Image
from psycopg import sql
from sqlalchemy import text
from testcontainers.core.container import DockerContainer

from app.admin.disputes import decide_dispute_case
from app.core.db.runtime import Database
from app.core.security.jwt import JwtKeySet
from app.domains.media.assets.service import process_validation_intent
from app.jobs.challenge_cleanup.processor import run_challenge_list_cleanup
from app.jobs.purge.processor import run_media_purge_sweep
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
        .public_bytes(
            serialization.Encoding.PEM,
            serialization.PublicFormat.SubjectPublicKeyInfo,
        )
        .decode()
    )
    return priv, pub


def _make_jpeg() -> bytes:
    img = Image.new("RGB", (32, 32), color=(47, 93, 70))
    buf = io.BytesIO()
    img.save(buf, format="JPEG")
    return buf.getvalue()


def test_evidence_through_dispute_checkpoint(monkeypatch: pytest.MonkeyPatch) -> None:
    with asyncio.Runner(loop_factory=asyncio.SelectorEventLoop) as runner:
        runner.run(_exercise_checkpoint(monkeypatch))


async def _exercise_checkpoint(monkeypatch: pytest.MonkeyPatch) -> None:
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
    monkeypatch.setenv("JWT_PUBLIC_KEYS", json.dumps({"test-s55-e2e": pub}))
    monkeypatch.setenv("JWT_ACTIVE_KID", "test-s55-e2e")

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

        rev_id, p1_id, admin_id = uuid4(), uuid4(), uuid4()
        s_rev, s_p1 = uuid4(), uuid4()
        circle_id = uuid4()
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
                    "INSERT INTO admin.admin_principals "
                    "(id, oidc_issuer, oidc_sub, email, display_name, active) "
                    "VALUES (%s, 'https://idp.local', 'adm-e2e', "
                    "'adm@risecircle.local', 'Adm', true)",
                    (admin_id,),
                )
                admin.execute(
                    "INSERT INTO circles.circles "
                    "(id, name_display, name_normalized, capacity, leader_id, invite_secret_hash) "
                    "VALUES (%s, 'E2E Circle', 'e2e circle', 6, %s, 'h')",
                    (circle_id, rev_id),
                )
                admin.execute(
                    "INSERT INTO circles.membership_periods "
                    "(id, circle_id, principal_id, role, joined_at) "
                    "VALUES (%s, %s, %s, 'leader', clock_timestamp() - interval '1 hour'), "
                    "(%s, %s, %s, 'member', clock_timestamp() - interval '1 hour')",
                    (uuid4(), circle_id, rev_id, uuid4(), circle_id, p1_id),
                )

        app = create_app()
        keys = JwtKeySet.from_env()
        rev_hdr = {"Authorization": f"Bearer {keys.issue_access(rev_id, s_rev)[0]}"}
        p1_hdr = {"Authorization": f"Bearer {keys.issue_access(p1_id, s_p1)[0]}"}
        jpeg_bytes = _make_jpeg()
        jpeg_sha = hashlib.sha256(jpeg_bytes).hexdigest()

        async with (
            app.router.lifespan_context(app),
            AsyncClient(transport=ASGITransport(app=app), base_url="http://localhost") as cli,
        ):
            # 1. Create challenge & accept
            r_ch = await cli.post(
                f"/v1/circles/{circle_id}/challenges",
                headers=rev_hdr,
                json={
                    "conditions": "E2E proof challenge",
                    "deadline": (now + timedelta(days=1)).isoformat(),
                    "participant_ids": [str(p1_id)],
                    "mode": "manual_proof",
                },
            )
            assert r_ch.status_code == 201
            att_id = r_ch.json()["attempts"][0]["attempt_id"]

            r_acc = await cli.post(
                f"/v1/attempts/{att_id}/decision",
                headers=p1_hdr,
                json={"choice": "accept"},
            )
            assert r_acc.status_code == 200

            # 2. Upload intent -> conditional PUT -> confirm -> isolate sanitize -> submit
            r_int = await cli.post(
                f"/v1/attempts/{att_id}/uploads",
                headers=p1_hdr,
                json={"kind": "image/jpeg", "bytes": len(jpeg_bytes), "sha256": jpeg_sha},
            )
            assert r_int.status_code == 201
            intent_id = r_int.json()["intent_id"]
            q_key = r_int.json()["url"].removeprefix("https://storage.local/quarantine/")
            assert (
                app.state.storage.put_via_signed_url(
                    key=q_key, body=jpeg_bytes, headers=r_int.json()["required_headers"]
                )
                == 200
            )
            assert (
                await cli.post(f"/v1/uploads/{intent_id}/confirm", headers=p1_hdr)
            ).status_code == 202

            worker_db = Database("worker")
            try:
                assert (
                    await process_validation_intent(
                        worker_db, app.state.storage, intent_id=UUID(intent_id), now=now
                    )
                    == "ready"
                )
                async with worker_db.transaction() as session:
                    await session.execute(
                        text("SELECT set_config('rise.scope', 'worker:media', true)")
                    )
                    asset_id = (
                        await session.execute(
                            text("SELECT id FROM media.media_assets WHERE intent_id = :iid"),
                            {"iid": intent_id},
                        )
                    ).scalar_one()
            finally:
                await worker_db.engine.dispose()

            r_sub = await cli.post(
                f"/v1/attempts/{att_id}/submit",
                headers=p1_hdr,
                json={"asset_id": str(asset_id)},
            )
            assert r_sub.status_code == 200
            assert r_sub.json()["state"] == "waiting_review"

            # 3. Reviewer mints grant -> streams once -> second fetch 410 -> confirms 204 -> purged
            r_grant = await cli.post(f"/v1/attempts/{att_id}/view-grants", headers=rev_hdr)
            assert r_grant.status_code == 201
            grant_id = r_grant.json()["grant_id"]
            path = r_grant.json()["path"]
            assert (await cli.get(path, headers=rev_hdr)).status_code == 200
            assert (await cli.get(path, headers=rev_hdr)).status_code == 410
            assert (
                await cli.post(f"/v1/views/{grant_id}/confirm", headers=rev_hdr)
            ).status_code == 204

            # 4. Reviewer fails -> cleanup -> participant appeals -> admin reverses
            r_fail = await cli.post(
                f"/v1/attempts/{att_id}/review",
                headers=rev_hdr,
                json={"verdict": "fail", "expected_version": 3},
            )
            assert r_fail.status_code == 200
            assert r_fail.json()["outcome"] == "failed"

            worker_db2 = Database("worker")
            try:
                assert await run_challenge_list_cleanup(worker_db2, now=now) == 1
                assert await run_media_purge_sweep(worker_db2, app.state.storage, now=now) == 0
            finally:
                await worker_db2.engine.dispose()

            r_disp = await cli.post(
                f"/v1/attempts/{att_id}/disputes",
                headers=p1_hdr,
                json={"statement": "E2E appeal"},
            )
            assert r_disp.status_code == 201
            case_id = r_disp.json()["case_id"]

            admin_db = Database("restricted_admin")
            try:
                async with admin_db.transaction() as session:
                    await session.execute(
                        text(
                            "INSERT INTO disputes.case_assignments (case_id, admin_id) "
                            "VALUES (:cid, :aid)"
                        ),
                        {"cid": case_id, "aid": admin_id},
                    )
                dec = await decide_dispute_case(
                    admin_db,
                    admin_id=admin_id,
                    case_id=UUID(case_id),
                    decision="reversed",
                    reason="E2E reversal",
                    expected_version=1,
                )
                assert dec.resulting_outcome == "unreviewed_pass"
            finally:
                await admin_db.engine.dispose()
