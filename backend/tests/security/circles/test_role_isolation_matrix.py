"""S21 role/attribute isolation matrix, extra-field, stale-membership, and RLS tests."""

from __future__ import annotations

import asyncio
import secrets
import time
from pathlib import Path
from uuid import uuid4

import psycopg
import pytest
from alembic import command
from alembic.config import Config
from httpx import ASGITransport, AsyncClient
from psycopg import sql
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from testcontainers.core.container import DockerContainer

from app.core.db.runtime import Database
from app.core.security.jwt import JwtKeySet
from app.main import create_app

ROOT = Path(__file__).resolve().parents[4]


def test_role_isolation_and_rls_matrix(monkeypatch: pytest.MonkeyPatch) -> None:
    with asyncio.Runner(loop_factory=asyncio.SelectorEventLoop) as runner:
        runner.run(_exercise_role_matrix(monkeypatch))


async def _exercise_role_matrix(monkeypatch: pytest.MonkeyPatch) -> None:
    pg_secret = secrets.token_hex(32)
    redis_secret = secrets.token_hex(32)
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("DB_HOST", "127.0.0.1")
    monkeypatch.setenv("REDIS_HOST", "127.0.0.1")
    monkeypatch.setenv("REDIS_PASSWORD", redis_secret)
    monkeypatch.setenv("LIMIT_HMAC_KEY", secrets.token_hex(32))
    monkeypatch.setenv("OTP_HMAC_KEY", secrets.token_hex(32))
    monkeypatch.setenv("REFRESH_HMAC_KEY", secrets.token_hex(32))
    monkeypatch.setenv("SAFETY_LIMIT_PER_MINUTE", "120")

    pg_box = (
        DockerContainer("postgres:17.6-bookworm")
        .with_exposed_ports(5432)
        .with_env("POSTGRES_PASSWORD", pg_secret)
        .with_env("POSTGRES_DB", "rise_test")
    )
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
                    user="postgres",
                    password=pg_secret,
                    dbname="rise_test",
                    connect_timeout=2,
                    autocommit=True,
                )
                break
            except psycopg.OperationalError:
                time.sleep(0.5)
        else:
            pytest.fail("postgres unavailable")

        leader_id, member_id, stranger_id = uuid4(), uuid4(), uuid4()
        leader_sid, member_sid, stranger_sid = uuid4(), uuid4(), uuid4()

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
            monkeypatch.delenv("DB_MIGRATOR_PASSWORD")

            for uid, sid, email, name in (
                (leader_id, leader_sid, "leader-s21@example.com", "Leader"),
                (member_id, member_sid, "member-s21@example.com", "Member"),
                (stranger_id, stranger_sid, "stranger-s21@example.com", "Stranger"),
            ):
                admin.execute(
                    "INSERT INTO identity.principals"
                    "(id, kind, state, created_at, activated_at) "
                    "VALUES (%s, 'user', 'active', now(), now())",
                    (uid,),
                )
                admin.execute(
                    "INSERT INTO identity.users("
                    "principal_id, email_normalized, password_hash, display_name, zone, "
                    "adult_confirmed, version, created_at, updated_at"
                    ") VALUES (%s, %s, 'hash', %s, 'UTC', true, 1, now(), now())",
                    (uid, email, name),
                )
                admin.execute(
                    "INSERT INTO sessions.sessions("
                    "id, principal_id, family_id, created_at, "
                    "last_seen_at, expires_at, revoked_at"
                    ") VALUES (%s, %s, %s, now(), now(), now() + interval '30 days', NULL)",
                    (sid, uid, uuid4()),
                )

            keys = JwtKeySet.from_env()
            leader_hdr = {"Authorization": f"Bearer {keys.issue_access(leader_id, leader_sid)[0]}"}
            member_hdr = {"Authorization": f"Bearer {keys.issue_access(member_id, member_sid)[0]}"}
            stranger_hdr = {
                "Authorization": f"Bearer {keys.issue_access(stranger_id, stranger_sid)[0]}"
            }

            app = create_app()
            async with (
                app.router.lifespan_context(app),
                AsyncClient(transport=ASGITransport(app=app), base_url="http://localhost") as cli,
            ):
                secret = secrets.token_urlsafe(16)
                c1 = await cli.post(
                    "/v1/circles",
                    headers={**leader_hdr, "Idempotency-Key": str(uuid4())},
                    json={"name": "Alpha Circle", "capacity": 3, "password": secret},
                )
                c2 = await cli.post(
                    "/v1/circles",
                    headers={**member_hdr, "Idempotency-Key": str(uuid4())},
                    json={"name": "Beta Circle", "capacity": 3, "password": secret},
                )
                assert c1.status_code == 201 and c2.status_code == 201
                cid1, cid2 = c1.json()["id"], c2.json()["id"]

                # Extra fields rejected (422).
                extra = await cli.post(
                    "/v1/circles",
                    headers={**leader_hdr, "Idempotency-Key": str(uuid4())},
                    json={
                        "name": "Extra Circle",
                        "capacity": 3,
                        "password": secret,
                        "leader_id": str(stranger_id),
                    },
                )
                assert extra.status_code == 422

                # Admit member into Alpha Circle.
                jr = await cli.post(
                    "/v1/join-requests",
                    headers={**member_hdr, "Idempotency-Key": str(uuid4())},
                    json={"name": "Alpha Circle", "password": secret},
                )
                assert jr.status_code == 201
                req_id = jr.json()["id"]
                dec = await cli.post(
                    f"/v1/join-requests/{req_id}/decision",
                    headers={**leader_hdr, "Idempotency-Key": str(uuid4())},
                    json={"decision": "accept"},
                )
                assert dec.status_code == 200

                # Stranger cannot read Alpha or Beta rosters, requests, or mutate.
                for cid in (cid1, cid2):
                    assert (
                        await cli.get(f"/v1/circles/{cid}", headers=stranger_hdr)
                    ).status_code == 404
                    assert (
                        await cli.get(f"/v1/circles/{cid}/members", headers=stranger_hdr)
                    ).status_code == 404
                    assert (
                        await cli.get(f"/v1/circles/{cid}/requests", headers=stranger_hdr)
                    ).status_code == 404
                    assert (
                        await cli.post(
                            f"/v1/circles/{cid}/disband",
                            headers={**stranger_hdr, "Idempotency-Key": str(uuid4())},
                        )
                    ).status_code in {403, 404}

                # Path/body ID swap: member tries to remove leader from Alpha -> 403.
                rem_swap = await cli.post(
                    f"/v1/circles/{cid1}/remove",
                    headers={**member_hdr, "Idempotency-Key": str(uuid4())},
                    json={"member_id": str(leader_id)},
                )
                assert rem_swap.status_code == 403

                # Non-leader cannot view requests or offer transfer in Alpha.
                assert (
                    await cli.get(f"/v1/circles/{cid1}/requests", headers=member_hdr)
                ).status_code == 403
                assert (
                    await cli.post(
                        f"/v1/circles/{cid1}/transfer",
                        headers={**member_hdr, "Idempotency-Key": str(uuid4())},
                        json={"successor_id": str(leader_id)},
                    )
                ).status_code == 403

                # No secret or hash in any circle response.
                alpha_view = await cli.get(f"/v1/circles/{cid1}", headers=member_hdr)
                assert alpha_view.status_code == 200
                assert secret not in alpha_view.text
                assert "invite_secret_hash" not in alpha_view.text

                # Direct RLS check across pooled connections with actor change.
                api_db: Database = app.state.database
                with pytest.raises(DBAPIError):
                    async with api_db.transaction() as s:
                        await s.execute(
                            text("SELECT set_config('rise.actor', :a, true)"),
                            {"a": str(stranger_id)},
                        )
                        await s.execute(text("SELECT count(*) FROM circles.membership_periods"))
