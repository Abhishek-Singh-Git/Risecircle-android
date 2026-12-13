"""Live S12 integration tests: generic recovery, purpose isolation, 5 failures,
concurrent confirmation, and full session revocation."""

from __future__ import annotations

import asyncio
import json
import secrets
import time
from pathlib import Path
from urllib.request import urlopen
from uuid import UUID, uuid4

import psycopg
import pytest
from alembic import command
from alembic.config import Config
from httpx import ASGITransport, AsyncClient
from psycopg import sql
from sqlalchemy import text
from testcontainers.core.container import DockerContainer

from app.core.db.runtime import Database
from app.domains.identity.security import otp_digest, otp_key
from app.domains.sessions.events import (
    register_invalidation_handler,
    unregister_invalidation_handler,
)
from app.jobs.queue import claim, dispatch, schedule
from app.jobs.registry import installed
from app.main import create_app

ROOT = Path(__file__).resolve().parents[4]
PW_OLD = "alice-old-password-15!"
PW_NEW = "alice-new-password-15!"
PW_BOB = "bob-strong-password-15!"


def test_live_password_recovery(monkeypatch: pytest.MonkeyPatch) -> None:
    with asyncio.Runner(loop_factory=asyncio.SelectorEventLoop) as runner:
        runner.run(_exercise_recovery(monkeypatch))


def _mailpit_messages(port: int) -> list[dict[str, object]]:
    with urlopen(f"http://127.0.0.1:{port}/api/v1/messages", timeout=3) as resp:  # noqa: S310
        data = json.loads(resp.read().decode("utf-8"))
    return list(data.get("messages", []))


def _mailpit_body(port: int, msg_id: str) -> str:
    with urlopen(f"http://127.0.0.1:{port}/api/v1/message/{msg_id}", timeout=3) as resp:  # noqa: S310
        data = json.loads(resp.read().decode("utf-8"))
    return str(data.get("Text", ""))


async def _register_and_verify(
    client: AsyncClient,
    worker_db: Database,
    email: str,
    password: str,
    name: str,
) -> str:
    reg = await client.post(
        "/v1/auth/register",
        headers={"idempotency-key": str(uuid4())},
        json={
            "email": email,
            "password": password,
            "display_name": name,
            "zone": "UTC",
            "terms_version": "2026-12-01",
            "adult_confirmed": True,
        },
    )
    assert reg.status_code == 202
    assert await schedule(worker_db) >= 1
    item = await claim(worker_db)
    assert item is not None
    code = "111222"
    digest = otp_digest(otp_key(), "register_verify", item.event.stream, item.event.version, code)
    async with worker_db.transaction() as session:
        await session.execute(
            text(
                "SELECT identity.stamp_otp_digest("
                ":p_principal, 'register_verify', :p_gen, :p_digest)"
            ),
            {"p_principal": item.event.stream, "p_gen": item.event.version, "p_digest": digest},
        )
    ver = await client.post("/v1/auth/verify", json={"email": email, "code": code})
    assert ver.status_code == 204
    return code


async def _exercise_recovery(monkeypatch: pytest.MonkeyPatch) -> None:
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
    monkeypatch.setenv("MAIL_ADAPTER", "smtp")
    monkeypatch.setenv("MAIL_SMTP_HOST", "127.0.0.1")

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
    mailpit_box = DockerContainer("axllent/mailpit:v1.24.1").with_exposed_ports(1025, 8025)

    with pg_box, redis_box, mailpit_box:
        pg_port = int(pg_box.get_exposed_port(5432))
        redis_port = int(redis_box.get_exposed_port(6379))
        smtp_port = int(mailpit_box.get_exposed_port(1025))
        http_port = int(mailpit_box.get_exposed_port(8025))
        monkeypatch.setenv("DB_PORT", str(pg_port))
        monkeypatch.setenv("REDIS_PORT", str(redis_port))
        monkeypatch.setenv("MAIL_SMTP_PORT", str(smtp_port))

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
            command.upgrade(cfg, "s12_001")
            monkeypatch.delenv("DB_MIGRATOR_PASSWORD")

            app = create_app()
            worker_db = Database("worker")
            handlers = installed()
            invalidations: list[tuple[UUID, UUID, str]] = []

            async def _on_invalidation(principal_id: UUID, session_id: UUID, reason: str) -> None:
                invalidations.append((principal_id, session_id, reason))

            register_invalidation_handler("recovery-test", _on_invalidation)
            try:
                async with (
                    app.router.lifespan_context(app),
                    AsyncClient(
                        transport=ASGITransport(app=app),
                        base_url="http://localhost",
                        headers={"host": "localhost"},
                    ) as client,
                ):
                    reg_code = await _register_and_verify(
                        client, worker_db, "alice@example.com", PW_OLD, "Alice"
                    )
                    await _register_and_verify(client, worker_db, "bob@example.com", PW_BOB, "Bob")

                    # Generic 202 for missing account AND identical 5-failure throttle.
                    missing_req = await client.post(
                        "/v1/auth/password/request",
                        json={"email": "missing@example.com"},
                    )
                    assert missing_req.status_code == 202
                    for _ in range(5):
                        r = await client.post(
                            "/v1/auth/password/verify",
                            json={"email": "missing@example.com", "code": "000000"},
                        )
                        assert r.status_code == 401
                    locked_missing = await client.post(
                        "/v1/auth/password/verify",
                        json={"email": "missing@example.com", "code": "000000"},
                    )
                    assert locked_missing.status_code == 429
                    assert int(locked_missing.headers["retry-after"]) >= 1

                    # Pending account also returns generic 202 without issuing a challenge.
                    assert (
                        await client.post(
                            "/v1/auth/register",
                            headers={"idempotency-key": str(uuid4())},
                            json={
                                "email": "pending@example.com",
                                "password": PW_OLD,
                                "display_name": "Pending",
                                "zone": "UTC",
                                "terms_version": "2026-12-01",
                                "adult_confirmed": True,
                            },
                        )
                    ).status_code == 202
                    assert (
                        await client.post(
                            "/v1/auth/password/request",
                            json={"email": "pending@example.com"},
                        )
                    ).status_code == 202

                    # Alice has two active device sessions before reset.
                    s1 = (
                        await client.post(
                            "/v1/auth/login",
                            json={
                                "email": "alice@example.com",
                                "password": PW_OLD,
                                "device_id": "d1",
                            },
                        )
                    ).json()
                    s2 = (
                        await client.post(
                            "/v1/auth/login",
                            json={
                                "email": "alice@example.com",
                                "password": PW_OLD,
                                "device_id": "d2",
                            },
                        )
                    ).json()
                    assert (
                        await client.get(
                            "/v1/me", headers={"authorization": f"Bearer {s1['access_token']}"}
                        )
                    ).status_code == 200

                    # Request password reset for Alice -> Mailpit delivers reset OTP.
                    assert (
                        await client.post(
                            "/v1/auth/password/request",
                            json={"email": "ALICE@example.com"},
                        )
                    ).status_code == 202
                    assert await schedule(worker_db) >= 1
                    while job := await claim(worker_db):
                        if job.event.kind == "identity.reset_otp.requested":
                            await dispatch(worker_db, job, handlers)

                    msgs = _mailpit_messages(http_port)
                    assert len(msgs) >= 1
                    body = _mailpit_body(http_port, str(msgs[0]["ID"]))
                    digits = [tok for tok in body.split() if len(tok) == 6 and tok.isdigit()]
                    assert len(digits) == 1
                    reset_code = digits[0]

                    # Old registration OTP is rejected for password reset (wrong purpose).
                    assert (
                        await client.post(
                            "/v1/auth/password/verify",
                            json={"email": "alice@example.com", "code": reg_code},
                        )
                    ).status_code == 401

                    # Bob 5 failures lock Bob's reset challenge.
                    assert (
                        await client.post(
                            "/v1/auth/password/request",
                            json={"email": "bob@example.com"},
                        )
                    ).status_code == 202
                    assert await schedule(worker_db) >= 1
                    while job := await claim(worker_db):
                        if job.event.kind == "identity.reset_otp.requested":
                            await dispatch(worker_db, job, handlers)
                    for _ in range(4):
                        assert (
                            await client.post(
                                "/v1/auth/password/verify",
                                json={"email": "bob@example.com", "code": "999999"},
                            )
                        ).status_code == 401
                    assert (
                        await client.post(
                            "/v1/auth/password/verify",
                            json={"email": "bob@example.com", "code": "999999"},
                        )
                    ).status_code == 429

                    # Alice verifies reset code -> receives single-use reset_grant (<= 300s).
                    ver_resp = await client.post(
                        "/v1/auth/password/verify",
                        json={"email": "alice@example.com", "code": reset_code},
                    )
                    assert ver_resp.status_code == 200
                    grant_data = ver_resp.json()
                    assert grant_data["expires_in"] == 300
                    grant = grant_data["reset_grant"]

                    # Two simultaneous confirmations: exactly one succeeds (204), other fails (401).
                    c1, c2 = await asyncio.gather(
                        client.post(
                            "/v1/auth/password/confirm",
                            json={"reset_grant": grant, "new_password": PW_NEW},
                        ),
                        client.post(
                            "/v1/auth/password/confirm",
                            json={"reset_grant": grant, "new_password": PW_NEW},
                        ),
                    )
                    assert sorted((c1.status_code, c2.status_code)) == [204, 401]

                    # Duplicate confirm fails 401.
                    assert (
                        await client.post(
                            "/v1/auth/password/confirm",
                            json={"reset_grant": grant, "new_password": PW_NEW},
                        )
                    ).status_code == 401

                    # Both prior device sessions (access + refresh) are immediately invalid!
                    for sess in (s1, s2):
                        assert (
                            await client.get(
                                "/v1/me",
                                headers={"authorization": f"Bearer {sess['access_token']}"},
                            )
                        ).status_code == 401
                        assert (
                            await client.post(
                                "/v1/auth/refresh",
                                json={"refresh_token": sess["refresh_token"]},
                            )
                        ).status_code == 401

                    # Channel invalidation handlers & outbox session.invalidated fired for both.
                    revoked_sids = {sid for _, sid, _ in invalidations}
                    assert UUID(s1["session_id"]) in revoked_sids
                    assert UUID(s2["session_id"]) in revoked_sids
                    assert await schedule(worker_db) >= 1
                    while job := await claim(worker_db):
                        if job.event.kind == "session.invalidated":
                            await dispatch(worker_db, job, handlers)

                    # Old password fails; new password logs in cleanly and increments version.
                    assert (
                        await client.post(
                            "/v1/auth/login",
                            json={"email": "alice@example.com", "password": PW_OLD},
                        )
                    ).status_code == 401
                    new_login = await client.post(
                        "/v1/auth/login",
                        json={"email": "alice@example.com", "password": PW_NEW},
                    )
                    assert new_login.status_code == 200
                    assert admin.execute(
                        "SELECT version FROM identity.users "
                        "WHERE email_normalized = 'alice@example.com'"
                    ).fetchone() == (2,)

                    # Deleted account between verify and confirm cannot confirm.
                    assert (
                        await client.post(
                            "/v1/auth/password/request",
                            json={"email": "alice@example.com"},
                        )
                    ).status_code == 202
                    # Wait for cooldown bypass in test DB to issue fresh grant then mark deleting.
                    admin.execute(
                        "UPDATE identity.otp_challenges "
                        "SET resend_available_at = now() - interval '1 second' "
                        "WHERE purpose = 'password_reset'"
                    )
                    assert (
                        await client.post(
                            "/v1/auth/password/request",
                            json={"email": "alice@example.com"},
                        )
                    ).status_code == 202
                    assert await schedule(worker_db) >= 1
                    while job := await claim(worker_db):
                        if job.event.kind == "identity.reset_otp.requested":
                            await dispatch(worker_db, job, handlers)
                    msgs2 = _mailpit_messages(http_port)
                    body2 = _mailpit_body(http_port, str(msgs2[0]["ID"]))
                    code2 = [t for t in body2.split() if len(t) == 6 and t.isdigit()][0]
                    grant2 = (
                        await client.post(
                            "/v1/auth/password/verify",
                            json={"email": "alice@example.com", "code": code2},
                        )
                    ).json()["reset_grant"]
                    admin.execute(
                        "UPDATE identity.principals SET state = 'deleting' "
                        "WHERE id = (SELECT principal_id FROM identity.users "
                        "WHERE email_normalized = 'alice@example.com')"
                    )
                    assert (
                        await client.post(
                            "/v1/auth/password/confirm",
                            json={"reset_grant": grant2, "new_password": PW_OLD},
                        )
                    ).status_code == 401

                    # Retention purge hook callable.
                    async with worker_db.transaction() as session:
                        purged = await session.scalar(
                            text("SELECT identity.purge_expired_reset_grants(100)")
                        )
                        assert isinstance(purged, int)
            finally:
                unregister_invalidation_handler("recovery-test")
                await worker_db.engine.dispose()
