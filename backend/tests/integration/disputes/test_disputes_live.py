"""Live PostgreSQL + Redis + FastAPI tests for S53 disputes without retained evidence."""

from __future__ import annotations

import asyncio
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
from fastapi import HTTPException
from httpx import ASGITransport, AsyncClient
from psycopg import sql
from sqlalchemy import text
from testcontainers.core.container import DockerContainer

from app.admin.disputes import decide_dispute_case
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


def test_disputes_live(monkeypatch: pytest.MonkeyPatch) -> None:
    with asyncio.Runner(loop_factory=asyncio.SelectorEventLoop) as runner:
        runner.run(_exercise_disputes_live(monkeypatch))


async def _exercise_disputes_live(monkeypatch: pytest.MonkeyPatch) -> None:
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
    monkeypatch.setenv("JWT_PUBLIC_KEYS", json.dumps({"test-s53": pub}))
    monkeypatch.setenv("JWT_ACTIVE_KID", "test-s53")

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

        rev_id, p1_id, stranger_id = uuid4(), uuid4(), uuid4()
        s_rev, s_p1, s_str = uuid4(), uuid4(), uuid4()
        admin1_id, admin2_id = uuid4(), uuid4()
        circle_id, ch_id, att_id = uuid4(), uuid4(), uuid4()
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
                for uid, sid in ((rev_id, s_rev), (p1_id, s_p1), (stranger_id, s_str)):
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
                for aid, sub in ((admin1_id, "admin-1"), (admin2_id, "admin-2")):
                    admin.execute(
                        "INSERT INTO admin.admin_principals "
                        "(id, oidc_issuer, oidc_sub, email, display_name, active) "
                        "VALUES (%s, 'https://idp.local', %s, %s, %s, true)",
                        (aid, sub, f"{sub}@risecircle.local", sub),
                    )
                admin.execute(
                    "INSERT INTO circles.circles "
                    "(id, name_display, name_normalized, capacity, leader_id, invite_secret_hash) "
                    "VALUES (%s, 'Dispute Circle', 'dispute circle', 6, %s, 'h')",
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
                    "VALUES (%s, %s, %s, 'Appeal test', %s, 'manual_proof')",
                    (ch_id, circle_id, rev_id, now + timedelta(days=1)),
                )
                admin.execute(
                    "INSERT INTO challenges.challenge_attempts "
                    "(id, challenge_id, circle_id, participant_id, reviewer_id, "
                    "mode, state, version, deadline, settled_at) "
                    "VALUES (%s, %s, %s, %s, %s, 'manual_proof', 'failed', 4, %s, %s)",
                    (att_id, ch_id, circle_id, p1_id, rev_id, now + timedelta(days=1), now),
                )
                admin.execute(
                    "INSERT INTO challenges.attempt_results "
                    "(attempt_id, outcome, reason, source, revision, resolved_at) "
                    "VALUES (%s, 'failed', 'reviewer_fail', 'human_review', 1, %s)",
                    (att_id, now),
                )

        app = create_app()
        keys = JwtKeySet.from_env()
        p1_hdr = {"Authorization": f"Bearer {keys.issue_access(p1_id, s_p1)[0]}"}
        rev_hdr = {"Authorization": f"Bearer {keys.issue_access(rev_id, s_rev)[0]}"}
        str_hdr = {"Authorization": f"Bearer {keys.issue_access(stranger_id, s_str)[0]}"}

        async with (
            app.router.lifespan_context(app),
            AsyncClient(transport=ASGITransport(app=app), base_url="http://localhost") as cli,
        ):
            # 1. Stranger cannot open appeal (403)
            r_str = await cli.post(
                f"/v1/attempts/{att_id}/disputes",
                headers=str_hdr,
                json={"statement": "Not my challenge"},
            )
            assert r_str.status_code == 403

            # 2. Participant opens dispute; reviewer submits written statement
            lookup = f"/v1/attempts/{att_id}/disputes"
            assert (await cli.get(lookup, headers=rev_hdr)).status_code == 404
            assert (await cli.get(lookup)).status_code == 401
            r_open = await cli.post(
                f"/v1/attempts/{att_id}/disputes",
                headers=p1_hdr,
                json={"statement": "I completed it before the deadline."},
            )
            assert r_open.status_code == 201
            case_id = r_open.json()["case_id"]
            assert r_open.json()["provisional"] is True

            for party in (rev_hdr, p1_hdr):
                found = await cli.get(lookup, headers=party)
                assert found.status_code == 200
                assert found.json()["case_id"] == case_id
                assert found.json()["attempt_id"] == str(att_id)
            outsider = await cli.get(lookup, headers=str_hdr)
            assert outsider.status_code == 404
            assert case_id not in outsider.text
            assert (
                await cli.get(f"/v1/attempts/{uuid4()}/disputes", headers=p1_hdr)
            ).status_code == 404
            r_resp = await cli.put(
                f"/v1/disputes/{case_id}/statement",
                headers=rev_hdr,
                json={"statement": "Photo was blurry."},
            )
            assert r_resp.status_code == 200
            assert len(r_resp.json()["statements"]) == 2

            # Stranger cannot read dispute (404/403 via RLS)
            r_str_get = await cli.get(f"/v1/disputes/{case_id}", headers=str_hdr)
            assert r_str_get.status_code in {403, 404}

            # 3. Assign admin1; restricted_admin cannot access media; unassigned admin2 -> 403
            admin_db = Database("restricted_admin")
            try:
                with pytest.raises(Exception) as media_err:
                    async with admin_db.transaction() as session:
                        await session.execute(text("SELECT count(*) FROM media.media_assets"))
                assert "permission denied" in str(media_err.value).lower()

                async with admin_db.transaction() as session:
                    await session.execute(
                        text(
                            "INSERT INTO disputes.case_assignments (case_id, admin_id) "
                            "VALUES (:cid, :aid)"
                        ),
                        {"cid": case_id, "aid": admin1_id},
                    )

                with pytest.raises(HTTPException) as unauth_adm:
                    await decide_dispute_case(
                        admin_db,
                        admin_id=admin2_id,
                        case_id=uuid_from(case_id),
                        decision="upheld",
                        reason="Not assigned",
                        expected_version=1,
                    )
                assert unauth_adm.value.status_code == 403

                # Assigned admin reverses failed -> unreviewed_pass (never full verified credit!)
                dec = await decide_dispute_case(
                    admin_db,
                    admin_id=admin1_id,
                    case_id=uuid_from(case_id),
                    decision="reversed",
                    reason="Reviewer misapplied rule",
                    expected_version=1,
                )
                assert dec.resulting_outcome == "unreviewed_pass"

                # Duplicate reversal rejected (409)
                with pytest.raises(HTTPException) as dup_err:
                    await decide_dispute_case(
                        admin_db,
                        admin_id=admin1_id,
                        case_id=uuid_from(case_id),
                        decision="upheld",
                        reason="Duplicate",
                        expected_version=2,
                    )
                assert dup_err.value.status_code == 409
            finally:
                await admin_db.engine.dispose()


def uuid_from(raw: str) -> UUID:
    return UUID(raw)
