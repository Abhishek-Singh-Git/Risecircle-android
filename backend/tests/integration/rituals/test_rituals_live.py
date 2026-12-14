"""Live PostgreSQL + Redis + FastAPI tests for S62 shared rituals."""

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

from app.core.db.runtime import Database
from app.core.security.jwt import JwtKeySet
from app.domains.rituals.service import cancel_rituals_on_member_exit, expand_occurrences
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


def test_dst_gap_and_repeated_hour_expansion() -> None:
    # 2026-03-08 02:30 in America/New_York is a nonexistent spring-forward gap -> skipped
    gap_windows = expand_occurrences(
        starts_at_local="2026-03-01T02:30:00",
        organizer_zone="America/New_York",
        duration_minutes=30,
        recurrence="weekly",
        occurrence_count=3,
        now=datetime(2026, 2, 20, 0, 0, tzinfo=UTC),
    )
    assert len(gap_windows) == 2
    assert gap_windows[0][1].isoformat() == "2026-03-01T07:30:00+00:00"
    assert gap_windows[1][1].isoformat() == "2026-03-15T06:30:00+00:00"

    # 2026-11-01 01:30 in America/New_York repeats -> fold=0 uses earlier EDT (-04:00) -> 05:30Z
    rep_windows = expand_occurrences(
        starts_at_local="2026-11-01T01:30:00",
        organizer_zone="America/New_York",
        duration_minutes=30,
        recurrence="once",
        occurrence_count=1,
        now=datetime(2026, 10, 25, 0, 0, tzinfo=UTC),
    )
    assert len(rep_windows) == 1
    assert rep_windows[0][1].isoformat() == "2026-11-01T05:30:00+00:00"


def test_rituals_live(monkeypatch: pytest.MonkeyPatch) -> None:
    with asyncio.Runner(loop_factory=asyncio.SelectorEventLoop) as runner:
        runner.run(_exercise_rituals_live(monkeypatch))


async def _exercise_rituals_live(monkeypatch: pytest.MonkeyPatch) -> None:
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
    monkeypatch.setenv("JWT_PUBLIC_KEYS", json.dumps({"test-s62": pub}))
    monkeypatch.setenv("JWT_ACTIVE_KID", "test-s62")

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

        org_id, peer_id, outsider_id = uuid4(), uuid4(), uuid4()
        s_org, s_peer, s_out = uuid4(), uuid4(), uuid4()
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
                for uid, sid in ((org_id, s_org), (peer_id, s_peer), (outsider_id, s_out)):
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
                    "VALUES (%s, 'Rituals Circle', 'rituals circle', 6, %s, 'h')",
                    (circle_id, org_id),
                )
                for idx, uid in enumerate((org_id, peer_id)):
                    admin.execute(
                        "INSERT INTO circles.membership_periods "
                        "(id, circle_id, principal_id, role, joined_at) "
                        "VALUES (%s, %s, %s, %s, clock_timestamp() - interval '1 hour')",
                        (uuid4(), circle_id, uid, "leader" if idx == 0 else "member"),
                    )

        app = create_app()
        keys = JwtKeySet.from_env()
        org_hdr = {"Authorization": f"Bearer {keys.issue_access(org_id, s_org)[0]}"}
        peer_hdr = {"Authorization": f"Bearer {keys.issue_access(peer_id, s_peer)[0]}"}

        start_local = now.replace(tzinfo=None).isoformat(timespec="seconds")

        async with (
            app.router.lifespan_context(app),
            AsyncClient(transport=ASGITransport(app=app), base_url="http://localhost") as cli,
        ):
            # Cross-circle invite denied
            r_cross = await cli.post(
                f"/v1/circles/{circle_id}/rituals",
                headers=org_hdr,
                json={
                    "title": "Phone-free dinner",
                    "preset_kind": "phone_free_dinner",
                    "organizer_zone": "UTC",
                    "starts_at_local": start_local,
                    "duration_minutes": 30,
                    "recurrence": "once",
                    "occurrence_count": 1,
                    "member_ids": [str(outsider_id)],
                },
            )
            assert r_cross.status_code == 403

            # Create ritual starting right now for 30 min (active window)
            r_create = await cli.post(
                f"/v1/circles/{circle_id}/rituals",
                headers=org_hdr,
                json={
                    "title": "Phone-free dinner",
                    "preset_kind": "phone_free_dinner",
                    "organizer_zone": "UTC",
                    "starts_at_local": start_local,
                    "duration_minutes": 30,
                    "recurrence": "weekly",
                    "occurrence_count": 2,
                    "member_ids": [str(peer_id)],
                },
            )
            assert r_create.status_code == 201
            ritual = r_create.json()
            rid = ritual["ritual_id"]
            occ1_id = ritual["occurrences"][0]["occurrence_id"]

            # Peer cannot check in before accepting
            assert (
                await cli.post(f"/v1/occurrences/{occ1_id}/check-in", headers=peer_hdr)
            ).status_code == 403

            # Peer accepts -> both check in once (duplicate check-in is idempotent)
            assert (
                await cli.post(
                    f"/v1/rituals/{rid}/decision",
                    headers=peer_hdr,
                    json={"decision": "accept"},
                )
            ).status_code == 200

            chk1 = await cli.post(f"/v1/occurrences/{occ1_id}/check-in", headers=peer_hdr)
            assert chk1.status_code == 200
            chk1_dup = await cli.post(f"/v1/occurrences/{occ1_id}/check-in", headers=peer_hdr)
            assert chk1_dup.status_code == 200

            # Future occurrence check-in outside window -> 409
            occ2_id = ritual["occurrences"][1]["occurrence_id"]
            assert (
                await cli.post(f"/v1/occurrences/{occ2_id}/check-in", headers=peer_hdr)
            ).status_code == 409

            # Peer sees checked_in_count == 1 (idempotent)
            my_rituals = (await cli.get("/v1/me/rituals", headers=peer_hdr)).json()["rituals"]
            assert my_rituals[0]["occurrences"][0]["checked_in_count"] == 1

            # Organizer cancels series
            r_cancel = await cli.post(f"/v1/rituals/{rid}/cancel", headers=org_hdr)
            assert r_cancel.status_code == 200
            assert r_cancel.json()["status"] == "canceled"

        # Organizer exit job cancels active rituals cleanly
        worker_db = Database("worker")
        try:
            async with worker_db.transaction() as session:
                await cancel_rituals_on_member_exit(
                    session,
                    circle_id=circle_id,
                    principal_id=org_id,
                    now=now + timedelta(seconds=10),
                )
        finally:
            await worker_db.engine.dispose()
