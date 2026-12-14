"""S43 E2E checkpoint: revocation and accountable support chain.

NOTE: P1 (live usage telemetry) and P2 (live OS restriction enforcement) remain
UNRESOLVED; this checkpoint certifies only synthetic usage and fake enforcement.
"""

from __future__ import annotations

import asyncio
import json
import secrets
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
from psycopg import sql
from testcontainers.core.container import DockerContainer

from app.core.db.runtime import Database
from app.core.security.context import Actor, scoped
from app.core.security.jwt import JwtKeySet
from app.domains.interventions.service import evaluate_snapshot
from app.domains.interventions.wire import EvaluateSnapshotIn
from app.domains.partners.service import assign_partner_for_doer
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


def test_support_checkpoint_e2e(monkeypatch: pytest.MonkeyPatch) -> None:
    with asyncio.Runner(loop_factory=asyncio.SelectorEventLoop) as runner:
        runner.run(_exercise_checkpoint(monkeypatch))


async def _exercise_checkpoint(monkeypatch: pytest.MonkeyPatch) -> None:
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
    monkeypatch.setenv("JWT_PUBLIC_KEYS", json.dumps({"test-s43-e2e": pub_pem}))
    monkeypatch.setenv("JWT_ACTIVE_KID", "test-s43-e2e")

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
                await asyncio.sleep(0.25)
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
            h1_id = uuid4()
            circle_id = uuid4()
            s_doer = uuid4()
            s_h1 = uuid4()
            now = datetime.now(UTC)
            offset_hours = (14 - now.hour) % 24
            zone = "UTC" if 8 <= now.hour < 22 else f"Etc/GMT-{offset_hours}"
            if offset_hours > 12:
                zone = f"Etc/GMT+{24 - offset_hours}"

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
                for pid, sid in ((doer_id, s_doer), (h1_id, s_h1)):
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
                owner_conn.execute(
                    "INSERT INTO circles.circles"
                    "(id, name_display, name_normalized, capacity, leader_id, invite_secret_hash) "
                    "VALUES (%s, 'E2E Support', 'e2e support', 8, %s, 'h')",
                    (circle_id, doer_id),
                )
                owner_conn.execute(
                    "INSERT INTO circles.membership_periods"
                    "(id, circle_id, principal_id, role, joined_at) "
                    "VALUES (%s, %s, %s, 'leader', clock_timestamp() - interval '1 hour'), "
                    "(%s, %s, %s, 'member', clock_timestamp() - interval '1 hour')",
                    (uuid4(), circle_id, doer_id, uuid4(), circle_id, h1_id),
                )

            app = create_app()
            keys = JwtKeySet.from_env()
            doer_hdr = {"Authorization": f"Bearer {keys.issue_access(doer_id, s_doer)[0]}"}
            h1_hdr = {"Authorization": f"Bearer {keys.issue_access(h1_id, s_h1)[0]}"}
            exp_ok = (now + timedelta(days=7)).isoformat()
            today = now.date()

            async with (
                app.router.lifespan_context(app),
                AsyncClient(transport=ASGITransport(app=app), base_url="http://localhost") as cli,
            ):
                # 1. Offer & accept contract with reminder, nudge, partner_alert, timeout
                off = await cli.post(
                    f"/v1/circles/{circle_id}/contracts",
                    headers=doer_hdr,
                    json={
                        "helper_id": str(h1_id),
                        "scopes": ["reminder", "nudge", "partner_alert", "timeout"],
                        "conditions": {
                            "app_package": "com.example.video",
                            "max_minutes": 30,
                            "daily_cap": 2,
                        },
                        "expires_at": exp_ok,
                    },
                )
                assert off.status_code == 201
                cid = off.json()["id"]
                acc = await cli.post(
                    f"/v1/contracts/{cid}/accept",
                    headers=h1_hdr,
                    json={"version": 1},
                )
                assert acc.status_code == 200

                # 2. Helper opts into availability and gets assigned
                av = await cli.put(
                    "/v1/me/availability",
                    headers=h1_hdr,
                    json={
                        "circle_id": str(circle_id),
                        "date": today.isoformat(),
                        "available": True,
                    },
                )
                assert av.status_code == 200

                db: Database = app.state.database
                doer_actor = Actor(subject=doer_id)
                worker_db = Database("worker")
                assigned = await assign_partner_for_doer(
                    worker_db, circle_id=circle_id, doer_id=doer_id
                )
                assert assigned == h1_id

                # 3. Configure budget & evaluate synthetic snapshot -> Stage 1 reminder
                r_rules = await cli.put(
                    "/v1/me/intervention-rules",
                    headers=doer_hdr,
                    json={
                        "rules": [
                            {
                                "app_package": "com.example.video",
                                "daily_budget_minutes": 20,
                            }
                        ]
                    },
                )
                assert r_rules.status_code == 200

                async with scoped(db, doer_actor, "interventions.eval", doer_id) as session:
                    out = await evaluate_snapshot(
                        session,
                        snapshot=EvaluateSnapshotIn(
                            doer_id=doer_id,
                            circle_id=circle_id,
                            contract_id=UUID(cid),
                            helper_id=h1_id,
                            app_package="com.example.video",
                            local_date=today,
                            revision=1,
                            observed_minutes=25,
                            coverage="COMPLETE",
                            as_of=now,
                            is_synthetic_test=True,
                        ),
                        now=now,
                    )
                    assert out.highest_stage == 1

                # 4. Helper sends nudge, then doer revokes contract -> next nudge 403/409
                n1 = await cli.post(
                    f"/v1/contracts/{cid}/nudges",
                    headers=h1_hdr,
                    json={"message": "Checking in!", "version": 1},
                )
                assert n1.status_code == 201

                rev = await cli.post(f"/v1/contracts/{cid}/revoke", headers=doer_hdr)
                assert rev.status_code == 200

                n2 = await cli.post(
                    f"/v1/contracts/{cid}/nudges",
                    headers=h1_hdr,
                    json={"message": "After revoke", "version": 1},
                )
                assert n2.status_code in (403, 409)
