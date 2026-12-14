"""Live PostgreSQL + Pillow + FFmpeg/ffprobe validation tests for S47."""

from __future__ import annotations

import asyncio
import hashlib
import io
import secrets
import subprocess
import tempfile
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import UUID, uuid4

import psycopg
import pytest
from alembic import command
from alembic.config import Config
from PIL import Image
from psycopg import sql
from sqlalchemy import text
from testcontainers.core.container import DockerContainer

from app.adapters.storage import InMemoryStorageAdapter
from app.core.db.runtime import Database
from app.domains.media.assets.service import (
    process_validation_intent,
    sweep_unattached_assets,
)

ROOT = Path(__file__).resolve().parents[4]


def _make_jpeg_with_exif() -> bytes:
    img = Image.new("RGB", (64, 64), color=(47, 93, 70))
    exif = Image.Exif()
    exif[0x010F] = "TestCamera"  # Make
    exif[0x8825] = {1: "N"}  # GPSInfo IFD
    buf = io.BytesIO()
    img.save(buf, format="JPEG", exif=exif.tobytes())
    return buf.getvalue()


def _make_synthetic_mp4(duration_s: str, *, with_gps: bool = False) -> bytes:
    with tempfile.TemporaryDirectory(prefix="rise_test_vid_") as tmp:
        out = Path(tmp) / "syn.mp4"
        cmd = [
            "ffmpeg",
            "-y",
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            f"color=c=0x2F5D46:s=64x64:r=25:d={duration_s}",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
        ]
        if with_gps:
            cmd.extend(["-metadata", "location=+37.7749-122.4194/"])
        cmd.append(str(out))
        res = subprocess.run(  # noqa: S603
            cmd, capture_output=True, text=True, timeout=20, shell=False, check=False
        )
        assert res.returncode == 0, res.stderr
        return out.read_bytes()


def test_media_validation_live(monkeypatch: pytest.MonkeyPatch) -> None:
    with asyncio.Runner(loop_factory=asyncio.SelectorEventLoop) as runner:
        runner.run(_exercise_media_validation_live(monkeypatch))


async def _exercise_media_validation_live(monkeypatch: pytest.MonkeyPatch) -> None:
    secret = secrets.token_hex(32)
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("APP_SECRET", secrets.token_hex(32))
    monkeypatch.setenv("DB_HOST", "127.0.0.1")

    pg_box = DockerContainer("postgres:17.6-bookworm").with_exposed_ports(5432)
    pg_box.with_env("POSTGRES_PASSWORD", secret).with_env("POSTGRES_DB", "rise_test")

    with pg_box:
        pg_port = int(pg_box.get_exposed_port(5432))
        monkeypatch.setenv("DB_PORT", str(pg_port))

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

        owner_id, rev_id = uuid4(), uuid4()
        circle_id, challenge_id, attempt_id = uuid4(), uuid4(), uuid4()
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
                for uid in (owner_id, rev_id):
                    admin.execute(
                        "INSERT INTO identity.principals "
                        "(id, kind, state, created_at, activated_at) "
                        "VALUES (%s, 'user', 'active', clock_timestamp(), clock_timestamp())",
                        (uid,),
                    )
                admin.execute(
                    "INSERT INTO circles.circles "
                    "(id, name_display, name_normalized, capacity, leader_id, invite_secret_hash) "
                    "VALUES (%s, 'Media Circle', 'media circle', 6, %s, 'h')",
                    (circle_id, rev_id),
                )
                admin.execute(
                    "INSERT INTO circles.membership_periods "
                    "(id, circle_id, principal_id, role, joined_at) "
                    "VALUES (%s, %s, %s, 'leader', clock_timestamp() - interval '1 hour'), "
                    "(%s, %s, %s, 'member', clock_timestamp() - interval '1 hour')",
                    (uuid4(), circle_id, rev_id, uuid4(), circle_id, owner_id),
                )
                admin.execute("SELECT set_config('rise.scope', 'worker:challenges', true)")
                admin.execute(
                    "INSERT INTO challenges.challenges "
                    "(id, circle_id, creator_id, conditions, deadline, mode) "
                    "VALUES (%s, %s, %s, 'Sanitize proof', %s, 'manual_proof')",
                    (challenge_id, circle_id, rev_id, now + timedelta(days=1)),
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
                        owner_id,
                        rev_id,
                        now + timedelta(days=1),
                    ),
                )

        storage = InMemoryStorageAdapter()
        worker_db = Database("worker")

        async def _insert_confirmed(raw: bytes, mime: str) -> tuple[UUID, str]:
            iid = uuid4()
            qkey = f"quarantine/{owner_id}/{attempt_id}/{iid}"
            storage.put_sanitized_bytes(key=qkey, data=raw, content_type=mime)
            async with worker_db.transaction() as session:
                await session.execute(text("SELECT set_config('rise.scope', 'worker:media', true)"))
                await session.execute(
                    text(
                        "INSERT INTO media.media_intents "
                        "(id, owner_id, attempt_id, object_key, kind, mime_type, "
                        "byte_length, sha256_hex, state, expires_at) "
                        "VALUES (:id, :owner, :aid, :key, :kind, :mime, "
                        ":bytes, :sha, 'confirmed', :exp)"
                    ),
                    {
                        "id": iid,
                        "owner": owner_id,
                        "aid": attempt_id,
                        "key": qkey,
                        "kind": "image" if mime.startswith("image/") else "video",
                        "mime": mime,
                        "bytes": len(raw),
                        "sha": hashlib.sha256(raw).hexdigest(),
                        "exp": now + timedelta(minutes=15),
                    },
                )
            return iid, qkey

        async def _mark_deleted(iid: UUID) -> None:
            async with worker_db.transaction() as session:
                await session.execute(text("SELECT set_config('rise.scope', 'worker:media', true)"))
                await session.execute(
                    text("UPDATE media.media_intents SET state = 'deleted' WHERE id = :iid"),
                    {"iid": iid},
                )

        try:
            # 1. JPEG with EXIF/GPS -> ready, EXIF stripped, raw purged
            jpeg_raw = _make_jpeg_with_exif()
            i_img, q_img = await _insert_confirmed(jpeg_raw, "image/jpeg")
            assert (
                await process_validation_intent(worker_db, storage, intent_id=i_img, now=now)
                == "ready"
            )
            assert storage.head_object(key=q_img) is None
            async with worker_db.transaction() as session:
                await session.execute(text("SELECT set_config('rise.scope', 'worker:media', true)"))
                skey = (
                    await session.execute(
                        text("SELECT sanitized_key FROM media.media_assets WHERE intent_id = :iid"),
                        {"iid": i_img},
                    )
                ).scalar_one()
            clean_jpeg = storage.read_object(key=str(skey))
            with Image.open(io.BytesIO(clean_jpeg)) as img:
                assert not img.info.get("exif")
            await _mark_deleted(i_img)

            # 2. Forged MIME -> rejected (corrupt_container), raw purged
            i_bad, q_bad = await _insert_confirmed(b"not-a-jpeg-file", "image/jpeg")
            assert (
                await process_validation_intent(worker_db, storage, intent_id=i_bad, now=now)
                == "rejected"
            )
            assert storage.head_object(key=q_bad) is None
            async with worker_db.transaction() as session:
                await session.execute(text("SELECT set_config('rise.scope', 'worker:media', true)"))
                reason = (
                    await session.execute(
                        text("SELECT rejection_reason FROM media.media_intents WHERE id = :iid"),
                        {"iid": i_bad},
                    )
                ).scalar_one()
                assert reason == "corrupt_container"

            # 3. Video boundary tests: 9.999s (ready), 10.000s (ready), 10.001s (rejected)
            vid_9999 = _make_synthetic_mp4("9.999", with_gps=True)
            i_v1, _ = await _insert_confirmed(vid_9999, "video/mp4")
            assert (
                await process_validation_intent(worker_db, storage, intent_id=i_v1, now=now)
                == "ready"
            )
            await _mark_deleted(i_v1)

            vid_10000 = _make_synthetic_mp4("10.000", with_gps=False)
            i_v2, _ = await _insert_confirmed(vid_10000, "video/mp4")
            assert (
                await process_validation_intent(worker_db, storage, intent_id=i_v2, now=now)
                == "ready"
            )

            # 4. Unattached asset sweep after 15m expiry
            swept = await sweep_unattached_assets(
                worker_db, storage, now=now + timedelta(minutes=16)
            )
            assert swept == 3

            vid_10001 = _make_synthetic_mp4("10.001", with_gps=False)
            i_v3, q_v3 = await _insert_confirmed(vid_10001, "video/mp4")
            assert (
                await process_validation_intent(worker_db, storage, intent_id=i_v3, now=now)
                == "rejected"
            )
            assert storage.head_object(key=q_v3) is None
            async with worker_db.transaction() as session:
                await session.execute(text("SELECT set_config('rise.scope', 'worker:media', true)"))
                v3_reason = (
                    await session.execute(
                        text("SELECT rejection_reason FROM media.media_intents WHERE id = :iid"),
                        {"iid": i_v3},
                    )
                ).scalar_one()
                assert v3_reason == "exceeds_duration"
        finally:
            await worker_db.engine.dispose()
