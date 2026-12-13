"""Live PostgreSQL 17 + Redis 7.4.12 + Mailpit integration tests for S10."""

from __future__ import annotations

import asyncio
import re
import secrets
import sys
import time
from pathlib import Path
from uuid import uuid4

import httpx
import psycopg
import pytest
from alembic import command
from alembic.config import Config
from httpx import ASGITransport, AsyncClient
from psycopg import sql
from testcontainers.core.container import DockerContainer

from app.adapters.mail.smtp import SmtpMailAdapter
from app.core.db.runtime import Database
from app.core.outbox.events import Event
from app.jobs.email.otp import make_otp_deliver, otp_effect
from app.jobs.queue import claim, dispatch, schedule
from app.jobs.registry import EVENTS, Handler
from app.main import create_app

ROOT = Path(__file__).resolve().parents[4]
POSTGRES_IMAGE = "postgres:17.6-bookworm"
REDIS_IMAGE = "redis:7.4.12-bookworm"
MAILPIT_IMAGE = "axllent/mailpit:v1.24.1"


def _wait_postgres(port: int, secret: str) -> psycopg.Connection[tuple[object, ...]]:
    for _ in range(60):
        try:
            return psycopg.connect(
                host="127.0.0.1",
                port=port,
                user="postgres",
                password=secret,
                dbname="rise_test",
                connect_timeout=2,
                autocommit=True,
            )
        except psycopg.OperationalError:
            time.sleep(0.5)
    raise AssertionError("PostgreSQL unavailable")


async def _wait_mailpit(http_port: int) -> None:
    async with httpx.AsyncClient(base_url=f"http://127.0.0.1:{http_port}", timeout=2.0) as client:
        for _ in range(40):
            try:
                if (await client.get("/api/v1/messages")).status_code == 200:
                    return
            except httpx.HTTPError:
                pass
            await asyncio.sleep(0.25)
    raise AssertionError("Mailpit unavailable")


def test_identity_registration_and_verification(monkeypatch: pytest.MonkeyPatch) -> None:
    with asyncio.Runner(
        loop_factory=asyncio.SelectorEventLoop if sys.platform == "win32" else None
    ) as runner:
        runner.run(_exercise_identity(monkeypatch))


async def _exercise_identity(monkeypatch: pytest.MonkeyPatch) -> None:
    pg_secret = secrets.token_hex(32)
    redis_secret = secrets.token_hex(32)
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("DB_HOST", "127.0.0.1")
    monkeypatch.setenv("REDIS_HOST", "127.0.0.1")
    monkeypatch.setenv("REDIS_PASSWORD", redis_secret)
    monkeypatch.setenv("LIMIT_HMAC_KEY", secrets.token_hex(32))
    monkeypatch.setenv("OTP_HMAC_KEY", secrets.token_hex(32))
    monkeypatch.setenv("SAFETY_LIMIT_PER_MINUTE", "2")
    monkeypatch.setenv("RISECIRCLE_HTTP_HOST", "localhost")
    monkeypatch.setenv("MAIL_ADAPTER", "smtp")
    monkeypatch.setenv("MAIL_SMTP_HOST", "127.0.0.1")

    pg_box = (
        DockerContainer(POSTGRES_IMAGE)
        .with_exposed_ports(5432)
        .with_env("POSTGRES_PASSWORD", pg_secret)
        .with_env("POSTGRES_DB", "rise_test")
    )
    redis_box = (
        DockerContainer(REDIS_IMAGE)
        .with_exposed_ports(6379)
        .with_command(
            ["redis-server", "--requirepass", redis_secret, "--save", "", "--appendonly", "no"]
        )
    )
    mail_box = DockerContainer(MAILPIT_IMAGE).with_exposed_ports(1025, 8025)

    with pg_box, redis_box, mail_box:
        pg_port = int(pg_box.get_exposed_port(5432))
        redis_port = int(redis_box.get_exposed_port(6379))
        smtp_port = int(mail_box.get_exposed_port(1025))
        mail_http_port = int(mail_box.get_exposed_port(8025))

        monkeypatch.setenv("DB_PORT", str(pg_port))
        monkeypatch.setenv("REDIS_PORT", str(redis_port))
        monkeypatch.setenv("MAIL_SMTP_PORT", str(smtp_port))

        admin = _wait_postgres(pg_port, pg_secret)
        try:
            admin.execute((ROOT / "ops/compose/bootstrap.sql").read_text(encoding="utf-8"))
            for role in ("api", "worker", "restricted_admin", "migrator"):
                pw = secrets.token_hex(32)
                monkeypatch.setenv(f"DB_{role.upper()}_PASSWORD", pw)
                admin.execute(
                    sql.SQL("ALTER ROLE {} PASSWORD {}").format(
                        sql.Identifier(role), sql.Literal(pw)
                    )
                )
            cfg = Config("alembic.ini")
            command.upgrade(cfg, "head")
            command.check(cfg)
            monkeypatch.delenv("DB_MIGRATOR_PASSWORD", raising=False)

            # Verify FORCE RLS and zero direct table access for runtime roles.
            for tbl in ("principals", "users", "terms_acceptances", "otp_challenges"):
                assert admin.execute(
                    "SELECT relrowsecurity AND relforcerowsecurity FROM pg_class "
                    "WHERE oid=%s::regclass",
                    (f"identity.{tbl}",),
                ).fetchone() == (True,)
                for role in ("api", "worker", "restricted_admin"):
                    assert admin.execute(
                        "SELECT has_table_privilege(%s,%s,'SELECT,INSERT,UPDATE,DELETE')",
                        (role, f"identity.{tbl}"),
                    ).fetchone() == (False,)

            await _wait_mailpit(mail_http_port)

            app = create_app()
            worker_db = Database("worker")
            handlers = {
                "email.otp.send": Handler(
                    effect=otp_effect,
                    deliver=make_otp_deliver(
                        mail_factory=lambda: SmtpMailAdapter(host="127.0.0.1", port=smtp_port),
                        db_factory=lambda: Database("worker"),
                    ),
                )
            }
            saved_events = EVENTS.copy()
            EVENTS["identity.otp.requested"] = ("email.otp.send",)
            try:
                async with (
                    app.router.lifespan_context(app),
                    AsyncClient(
                        transport=ASGITransport(app=app), base_url="http://localhost"
                    ) as http,
                    httpx.AsyncClient(base_url=f"http://127.0.0.1:{mail_http_port}") as mailpit,
                ):
                    # 1. Register with un-normalized email -> 202 generic, pending state.
                    r1 = await http.post(
                        "/v1/auth/register",
                        headers={"Idempotency-Key": str(uuid4())},
                        json={
                            "email": "  Alice.One@Example.COM ",
                            "password": "correct horse battery staple",
                            "display_name": "Alice",
                            "zone": "Asia/Kolkata",
                            "terms_version": "2026-12-13",
                            "adult_confirmed": True,
                        },
                    )
                    assert r1.status_code == 202 and r1.json() == {"status": "accepted"}

                    # Worker delivers OTP to Mailpit.
                    assert await schedule(worker_db) == 1
                    item = await claim(worker_db)
                    assert item is not None
                    await dispatch(worker_db, item, handlers)

                    msgs = (await mailpit.get("/api/v1/messages")).json()["messages"]
                    assert len(msgs) == 1
                    msg_id = msgs[0]["ID"]
                    detail = (await mailpit.get(f"/api/v1/message/{msg_id}")).json()
                    assert detail["To"][0]["Address"] == "alice.one@example.com"
                    match = re.search(r"\b([0-9]{6})\b", detail["Text"])
                    assert match is not None
                    code1 = match.group(1)

                    # Wrong code fails 401; principal stays pending.
                    assert (
                        await http.post(
                            "/v1/auth/verify",
                            json={"email": "alice.one@example.com", "code": "000000"},
                        )
                    ).status_code == 401
                    assert admin.execute("SELECT state FROM identity.principals").fetchone() == (
                        "pending",
                    )

                    # Verify with normalized lowercase email -> 204 active; double verify fails 401.
                    assert (
                        await http.post(
                            "/v1/auth/verify",
                            json={"email": "alice.one@example.com", "code": code1},
                        )
                    ).status_code == 204
                    assert admin.execute(
                        "SELECT state, activated_at IS NOT NULL, expires_at IS NULL "
                        "FROM identity.principals"
                    ).fetchone() == ("active", True, True)
                    assert (
                        await http.post(
                            "/v1/auth/verify",
                            json={"email": "alice.one@example.com", "code": code1},
                        )
                    ).status_code == 401

                    # 2. Simultaneous registration with two normalized variants -> 1 principal.
                    res_a, res_b = await asyncio.gather(
                        http.post(
                            "/v1/auth/register",
                            headers={"Idempotency-Key": str(uuid4())},
                            json={
                                "email": "Bob@Example.COM",
                                "password": "another-strong-password-15",
                                "display_name": "Bob",
                                "zone": "UTC",
                                "terms_version": "2026-12-13",
                                "adult_confirmed": True,
                            },
                        ),
                        http.post(
                            "/v1/auth/register",
                            headers={"Idempotency-Key": str(uuid4())},
                            json={
                                "email": "  bob@example.com ",
                                "password": "another-strong-password-15",
                                "display_name": "Bob",
                                "zone": "UTC",
                                "terms_version": "2026-12-13",
                                "adult_confirmed": True,
                            },
                        ),
                    )
                    assert res_a.status_code == 202 and res_b.status_code == 202
                    assert admin.execute(
                        "SELECT count(*) FROM identity.users "
                        "WHERE email_normalized='bob@example.com'"
                    ).fetchone() == (1,)

                    # Drain Bob gen 1 job, bypass cooldown, trigger resend -> gen 2;
                    # stale gen 1 skips.
                    assert await schedule(worker_db) == 1
                    bob_gen1 = await claim(worker_db)
                    assert bob_gen1 is not None
                    await dispatch(worker_db, bob_gen1, handlers)

                    admin.execute(
                        "UPDATE identity.otp_challenges "
                        "SET resend_available_at=now()-interval '1 second' "
                        "WHERE principal_id=%s",
                        (bob_gen1.event.stream,),
                    )
                    assert (
                        await http.post(
                            "/v1/auth/otp/send",
                            json={"email": "bob@example.com", "purpose": "register_verify"},
                        )
                    ).status_code == 202
                    # Older generation arriving late is rejected silently by stamp_otp_digest.
                    stale_event = Event.model_validate(
                        {**bob_gen1.event.model_dump(), "version": 1}
                    )
                    before_count = len((await mailpit.get("/api/v1/messages")).json()["messages"])
                    await handlers["email.otp.send"].deliver(stale_event)  # type: ignore[misc]
                    assert (
                        len((await mailpit.get("/api/v1/messages")).json()["messages"])
                        == before_count
                    )

                    # Deliver gen 2, then test lockout after 5 wrong attempts.
                    assert await schedule(worker_db) == 1
                    bob_gen2 = await claim(worker_db)
                    assert bob_gen2 is not None and bob_gen2.event.version == 2
                    await dispatch(worker_db, bob_gen2, handlers)

                    for _attempt in range(4):
                        assert (
                            await http.post(
                                "/v1/auth/verify",
                                json={"email": "bob@example.com", "code": "999999"},
                            )
                        ).status_code == 401
                    assert (
                        await http.post(
                            "/v1/auth/verify",
                            json={"email": "bob@example.com", "code": "999999"},
                        )
                    ).status_code == 429

                    # 3. Expired pending account purge (D21) + bounced Mailpit queue retry.
                    assert (
                        await http.post(
                            "/v1/auth/register",
                            headers={"Idempotency-Key": str(uuid4())},
                            json={
                                "email": "carol@example.com",
                                "password": "carol-password-15-chars",
                                "display_name": "Carol",
                                "zone": "UTC",
                                "terms_version": "2026-12-13",
                                "adult_confirmed": True,
                            },
                        )
                    ).status_code == 202
                    assert await schedule(worker_db) == 1
                    carol_job = await claim(worker_db)
                    assert carol_job is not None

                    # Simulate Mailpit outage -> dispatch logs failure & schedules retry.
                    mail_box.get_wrapped_container().stop(timeout=1)
                    await dispatch(worker_db, carol_job, handlers)
                    assert admin.execute(
                        "SELECT state, attempt FROM infra.jobs WHERE id=%s",
                        (carol_job.job,),
                    ).fetchone() == ("ready", 1)

                    # Within 60s cooldown -> 202 with no new job (uses 2nd address slot).
                    assert (
                        await http.post(
                            "/v1/auth/otp/send",
                            json={"email": "carol@example.com", "purpose": "register_verify"},
                        )
                    ).status_code == 202
                    assert await schedule(worker_db) == 0

                    # Address limit 3 sends/hour: Carol used 2 sends, 3rd -> 202, 4th -> 429.
                    admin.execute(
                        "UPDATE identity.otp_challenges "
                        "SET resend_available_at=now()-interval '1 second'"
                    )
                    assert (
                        await http.post(
                            "/v1/auth/otp/send",
                            json={"email": "carol@example.com", "purpose": "register_verify"},
                        )
                    ).status_code == 202
                    assert (
                        await http.post(
                            "/v1/auth/otp/send",
                            json={"email": "carol@example.com", "purpose": "register_verify"},
                        )
                    ).status_code == 429

                    # Expire pending registration -> purge_expired_pending deletes Carol.
                    admin.execute(
                        "UPDATE identity.principals SET expires_at=now()-interval '1 second' "
                        "WHERE state='pending' AND id=%s",
                        (carol_job.event.stream,),
                    )
                    purged = admin.execute("SELECT identity.purge_expired_pending(100)").fetchone()
                    assert purged is not None and isinstance(purged[0], int) and purged[0] >= 1
            finally:
                EVENTS.clear()
                EVENTS.update(saved_events)
                await worker_db.engine.dispose()
        finally:
            admin.close()
