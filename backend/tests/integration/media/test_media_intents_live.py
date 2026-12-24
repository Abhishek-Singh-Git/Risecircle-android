"""Live PostgreSQL + Redis + FastAPI integration tests for S46 private proof upload intents."""

from __future__ import annotations

import asyncio
import hashlib
import io
import json
import secrets
import ssl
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

from app.adapters.storage.local import configured_storage, digest
from app.core.db.runtime import Database
from app.core.security.jwt import JwtKeySet
from app.jobs.orphans.processor import sweep_orphan_uploads
from app.jobs.queue import claim, dispatch, schedule
from app.jobs.registry import installed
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


def test_media_intents_live(monkeypatch: pytest.MonkeyPatch, proof_tls: ssl.SSLContext) -> None:
    with asyncio.Runner(loop_factory=asyncio.SelectorEventLoop) as runner:
        runner.run(_exercise_media_intents_live(monkeypatch, proof_tls))


async def _exercise_media_intents_live(
    monkeypatch: pytest.MonkeyPatch, proof_tls: ssl.SSLContext
) -> None:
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
    monkeypatch.setenv("JWT_PUBLIC_KEYS", json.dumps({"test-s46": pub}))
    monkeypatch.setenv("JWT_ACTIVE_KID", "test-s46")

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

            reviewer_id, p1_id = uuid4(), uuid4()
            s_rev, s_p1 = uuid4(), uuid4()
            circle_id = uuid4()
            challenge_id, attempt_id = uuid4(), uuid4()
            now = datetime.now(UTC)

            with admin.transaction():
                admin.execute("SET LOCAL ROLE rise_owner")
                for uid, sid in ((reviewer_id, s_rev), (p1_id, s_p1)):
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
                    "VALUES (%s, 'Proof Circle', 'proof circle', 6, %s, 'h')",
                    (circle_id, reviewer_id),
                )
                admin.execute(
                    "INSERT INTO circles.membership_periods "
                    "(id, circle_id, principal_id, role, joined_at) "
                    "VALUES (%s, %s, %s, 'leader', clock_timestamp() - interval '1 hour'), "
                    "(%s, %s, %s, 'member', clock_timestamp() - interval '1 hour')",
                    (uuid4(), circle_id, reviewer_id, uuid4(), circle_id, p1_id),
                )
                admin.execute("SELECT set_config('rise.scope', 'worker:challenges', true)")
                admin.execute(
                    "INSERT INTO challenges.challenges "
                    "(id, circle_id, creator_id, conditions, deadline, mode) "
                    "VALUES (%s, %s, %s, 'Upload photo proof', %s, 'manual_proof')",
                    (challenge_id, circle_id, reviewer_id, now + timedelta(days=1)),
                )
                admin.execute(
                    "INSERT INTO challenges.challenge_attempts "
                    "(id, challenge_id, circle_id, participant_id, reviewer_id, "
                    "mode, state, version, deadline) "
                    "VALUES (%s, %s, %s, %s, %s, 'manual_proof', 'accepted', 2, %s)",
                    (
                        attempt_id,
                        challenge_id,
                        circle_id,
                        p1_id,
                        reviewer_id,
                        now + timedelta(days=1),
                    ),
                )

        app = create_app()
        keys = JwtKeySet.from_env()
        p1_hdr = {"Authorization": f"Bearer {keys.issue_access(p1_id, s_p1)[0]}"}
        rev_hdr = {"Authorization": f"Bearer {keys.issue_access(reviewer_id, s_rev)[0]}"}

        good_bytes = b"\xff\xd8\xff\xe0" + b"0" * 128
        good_sha = hashlib.sha256(good_bytes).hexdigest()

        async with (
            app.router.lifespan_context(app),
            AsyncClient(verify=proof_tls, trust_env=False) as provider,
            AsyncClient(transport=ASGITransport(app=app), base_url="http://localhost") as cli,
        ):
            storage = app.state.storage

            # 1. Oversized image rejected (422) and non-participant rejected (403)
            r_big = await cli.post(
                f"/v1/attempts/{attempt_id}/uploads",
                headers=p1_hdr,
                json={"kind": "image/jpeg", "bytes": 9_000_000, "sha256": good_sha},
            )
            assert r_big.status_code == 422

            r_other = await cli.post(
                f"/v1/attempts/{attempt_id}/uploads",
                headers=rev_hdr,
                json={"kind": "image/jpeg", "bytes": len(good_bytes), "sha256": good_sha},
            )
            assert r_other.status_code == 403

            # 2. Issue signed upload intent
            r_int = await cli.post(
                f"/v1/attempts/{attempt_id}/uploads",
                headers=p1_hdr,
                json={"kind": "image/jpeg", "bytes": len(good_bytes), "sha256": good_sha},
            )
            assert r_int.status_code == 201
            body = r_int.json()
            intent_id = body["intent_id"]
            req_headers = body["required_headers"]
            key = f"quarantine/{p1_id}/{attempt_id}/{intent_id}"
            assert key not in body["url"]
            assert (await provider.get(body["url"])).status_code == 405

            # Confirm before upload -> 409
            r_missing = await cli.post(f"/v1/uploads/{intent_id}/confirm", headers=p1_hdr)
            assert r_missing.status_code == 409

            # Wrong digest rejected at provider (400)
            bad_put = await provider.put(
                body["url"], content=b"x" * len(good_bytes), headers=req_headers
            )
            assert bad_put.status_code == 400
            for expected in (200, 412):
                result = await provider.put(body["url"], content=good_bytes, headers=req_headers)
                assert result.status_code == expected

            # Confirm once -> 202; second confirm -> 409
            r_conf1 = await cli.post(f"/v1/uploads/{intent_id}/confirm", headers=p1_hdr)
            assert r_conf1.status_code == 202
            assert r_conf1.json()["state"] == "confirmed"

            r_conf2 = await cli.post(f"/v1/uploads/{intent_id}/confirm", headers=p1_hdr)
            assert r_conf2.status_code == 409

            # Status returns metadata only (no URL)
            r_stat = await cli.get(f"/v1/uploads/{intent_id}", headers=p1_hdr)
            assert r_stat.status_code == 200
            assert "url" not in r_stat.json()
            assert r_stat.json()["state"] == "confirmed"
            assert r_stat.json()["asset_id"] is None

            # 3. Orphan sweep deletes expired pending_upload objects and records delete_receipts
            worker_db = Database("worker")
            try:
                orphan_id = uuid4()
                orphan_key = f"quarantine/{p1_id}/{attempt_id}/{orphan_id}"
                worker_store = configured_storage()
                assert worker_store is not None and worker_store is not storage
                handlers = installed(media=(worker_db, worker_store))

                async def dispatch_intent(target: UUID) -> None:
                    assert await schedule(worker_db) == 1
                    item = await claim(worker_db)
                    assert item is not None and item.handler == "media.validation.process"
                    assert item.event.resource_id == target
                    await dispatch(worker_db, item, handlers)
                    with psycopg.connect(
                        host="127.0.0.1",
                        port=pg_port,
                        dbname="rise_test",
                        user="postgres",
                        password=secret,
                    ) as check:
                        assert check.execute(
                            "SELECT count(*) FROM infra.handler_receipts "
                            "WHERE handler=%s AND event_id=%s",
                            (item.handler, item.event.event_id),
                        ).fetchone() == (1,)

                await dispatch_intent(UUID(intent_id))
                rejected = await cli.get(f"/v1/uploads/{intent_id}", headers=p1_hdr)
                assert rejected.json()["state"] == "rejected"
                assert storage.head_object(key=key) is None
                orphan = storage.sign_conditional_put(
                    key=orphan_key,
                    content_type="image/jpeg",
                    content_length=len(good_bytes),
                    sha256_b64=digest(good_bytes),
                )
                put = await provider.put(
                    orphan.url, content=good_bytes, headers=orphan.required_headers
                )
                assert put.status_code == 200
                async with worker_db.transaction() as session:
                    await session.execute(
                        text("SELECT set_config('rise.scope', 'worker:media', true)")
                    )
                    await session.execute(
                        text(
                            "INSERT INTO media.media_intents "
                            "(id, owner_id, attempt_id, object_key, kind, mime_type, "
                            "byte_length, sha256_hex, state, expires_at) "
                            "VALUES (:id, :owner, :aid, :key, 'image', 'image/jpeg', "
                            ":bytes, :sha, 'pending_upload', :exp)"
                        ),
                        {
                            "id": orphan_id,
                            "owner": p1_id,
                            "aid": attempt_id,
                            "key": orphan_key,
                            "bytes": len(good_bytes),
                            "sha": good_sha,
                            "exp": now - timedelta(minutes=1),
                        },
                    )
                swept = await sweep_orphan_uploads(worker_db, storage, now=now)
                assert swept == 1
                assert storage.head_object(key=orphan_key) is None
                async with worker_db.transaction() as session:
                    await session.execute(
                        text("SELECT set_config('rise.scope', 'worker:media', true)")
                    )
                    rc = (
                        await session.execute(
                            text("SELECT reason FROM media.delete_receipts WHERE intent_id = :iid"),
                            {"iid": orphan_id},
                        )
                    ).scalar_one()
                    assert rc == "expired"

                # Use the real validator, not a seeded reference, to bridge S46 through S48.
                image = io.BytesIO()
                Image.new("RGB", (64, 64), "green").save(image, format="JPEG")
                photo = image.getvalue()
                created = await cli.post(
                    f"/v1/attempts/{attempt_id}/uploads",
                    headers=p1_hdr,
                    json={
                        "kind": "image/jpeg",
                        "bytes": len(photo),
                        "sha256": hashlib.sha256(photo).hexdigest(),
                    },
                )
                assert created.status_code == 201
                upload = created.json()
                iid = UUID(upload["intent_id"])
                url = f"/v1/uploads/{iid}"
                object_key = f"quarantine/{p1_id}/{attempt_id}/{iid}"
                put = await provider.put(
                    upload["url"], content=photo, headers=upload["required_headers"]
                )
                assert put.status_code == 200
                assert (await cli.post(f"{url}/confirm", headers=p1_hdr)).status_code == 202
                await dispatch_intent(iid)
                assert storage.head_object(key=object_key) is None
                assert (await cli.get(url, headers=rev_hdr)).status_code == 404
                ready = await cli.get(url, headers=p1_hdr)
                assert ready.status_code == 200
                data = ready.json()
                assert data["state"] == "ready" and data["attempt_id"] == str(attempt_id)
                assert UUID(data["asset_id"]) != iid
                assert set(data) == {
                    "intent_id",
                    "attempt_id",
                    "kind",
                    "state",
                    "asset_id",
                    "rejection_reason",
                    "expires_at",
                }
                submit_url = f"/v1/attempts/{attempt_id}/submit"
                wrong = await cli.post(submit_url, headers=p1_hdr, json={"asset_id": str(iid)})
                assert wrong.status_code == 409
                submitted = await cli.post(
                    submit_url, headers=p1_hdr, json={"asset_id": data["asset_id"]}
                )
                assert submitted.status_code == 200
                assert submitted.json()["state"] == "waiting_review"
                assert (await cli.get(url, headers=p1_hdr)).json()["asset_id"] is None
            finally:
                await worker_db.engine.dispose()
