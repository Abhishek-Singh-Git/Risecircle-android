"""Live PostgreSQL + Redis + FastAPI integration tests for S65 web & header account deletion."""

from __future__ import annotations

import asyncio
import json
import re
import secrets
import time
from datetime import UTC, datetime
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
from sqlalchemy import text
from testcontainers.core.container import DockerContainer

from app.core.db.runtime import Database
from app.core.outbox.events import Event
from app.core.security.jwt import JwtKeySet
from app.domains.erasure.service import execute_erasure_cascade
from app.domains.identity.security import hash_password
from app.jobs.email.otp import make_deletion_otp_deliver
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


class _CaptureMail:
    def __init__(self) -> None:
        self.sent: list[tuple[str, str, str]] = []

    async def send_otp(self, recipient: str, code: str, purpose: str) -> None:
        self.sent.append((recipient, code, purpose))


def _extract_input(html: str, name: str) -> str:
    match = re.search(rf'name="{re.escape(name)}"\s+value="([^"]+)"', html)
    assert match is not None, f"missing input {name}"
    return match.group(1)


def _extract_receipt(html: str) -> str:
    match = re.search(r"<p><code>([A-Za-z0-9_-]{16,128})</code></p>", html)
    assert match is not None, "missing receipt token in HTML"
    return match.group(1)


def test_web_deletion_and_header_status_live(monkeypatch: pytest.MonkeyPatch) -> None:
    with asyncio.Runner(loop_factory=asyncio.SelectorEventLoop) as runner:
        runner.run(_exercise_web_deletion(monkeypatch))


async def _exercise_web_deletion(monkeypatch: pytest.MonkeyPatch) -> None:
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
    monkeypatch.setenv("JWT_PUBLIC_KEYS", json.dumps({"test-s65": pub}))
    monkeypatch.setenv("JWT_ACTIVE_KID", "test-s65")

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

        owner_pid = uuid4()
        owner_sid = uuid4()
        member_pid = uuid4()
        member_sid = uuid4()
        circle_id = uuid4()
        now = datetime.now(UTC)
        pw_hash = await hash_password("CorrectHorseBatteryStaple99!")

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
                for pid, sid, email, name in (
                    (owner_pid, owner_sid, "owner@example.com", "Circle Owner"),
                    (member_pid, member_sid, "member@example.com", "Regular Member"),
                ):
                    admin.execute(
                        "INSERT INTO identity.principals "
                        "(id, kind, state, created_at, activated_at) "
                        "VALUES (%s, 'user', 'active', %s, %s)",
                        (pid, now, now),
                    )
                    admin.execute(
                        "INSERT INTO identity.users "
                        "(principal_id, email_normalized, password_hash, display_name, "
                        "zone, adult_confirmed, created_at) "
                        "VALUES (%s, %s, %s, %s, 'UTC', true, %s)",
                        (pid, email, pw_hash, name, now),
                    )
                    admin.execute(
                        "INSERT INTO sessions.sessions "
                        "(id, principal_id, family_id, device_id, created_at, expires_at, "
                        "last_seen_at) VALUES (%s, %s, %s, 'dev', clock_timestamp(), "
                        "clock_timestamp() + interval '1 day', clock_timestamp())",
                        (sid, pid, uuid4()),
                    )
                admin.execute(
                    "INSERT INTO circles.circles "
                    "(id, name_display, name_normalized, capacity, leader_id, invite_secret_hash) "
                    "VALUES (%s, 'Owned Circle', 'owned circle', 6, %s, 'h')",
                    (circle_id, owner_pid),
                )
                admin.execute(
                    "INSERT INTO circles.membership_periods "
                    "(id, circle_id, principal_id, role, joined_at) "
                    "VALUES (%s, %s, %s, 'leader', clock_timestamp() - interval '1 hour'), "
                    "(%s, %s, %s, 'member', clock_timestamp() - interval '1 hour')",
                    (uuid4(), circle_id, owner_pid, uuid4(), circle_id, member_pid),
                )

        app = create_app()
        keys = JwtKeySet.from_env()
        owner_hdr = {"Authorization": f"Bearer {keys.issue_access(owner_pid, owner_sid)[0]}"}
        member_hdr = {"Authorization": f"Bearer {keys.issue_access(member_pid, member_sid)[0]}"}
        mailer = _CaptureMail()
        deliver = make_deletion_otp_deliver(mail_factory=lambda: mailer)

        async with (
            app.router.lifespan_context(app),
            AsyncClient(transport=ASGITransport(app=app), base_url="http://localhost") as cli,
        ):
            # 1. GET /delete-account sets CSRF cookie + security headers, never mutates state.
            page = await cli.get("/delete-account")
            assert page.status_code == 200
            assert page.headers["cache-control"] == "no-store"
            assert page.headers["x-frame-options"] == "DENY"
            assert page.headers["referrer-policy"] == "no-referrer"
            csrf = _extract_input(page.text, "csrf_token")
            assert page.cookies.get("rise_delete_csrf") == csrf

            # 2. Content-Type boundaries stay strict.
            bad_form_json = await cli.post("/delete-account/request", json={"email": "a@b.co"})
            assert bad_form_json.status_code == 415
            bad_api_form = await cli.post(
                "/v1/me/deletion",
                headers={**member_hdr, "content-type": "application/x-www-form-urlencoded"},
                content="password=x",
            )
            assert bad_api_form.status_code == 415

            # 3. CSRF rejections (missing token, wrong token, cross-site, bad Origin).
            no_csrf = await cli.post(
                "/delete-account/request",
                data={"email": "member@example.com"},
            )
            assert no_csrf.status_code == 403
            bad_csrf = await cli.post(
                "/delete-account/request",
                data={"email": "member@example.com", "csrf_token": "wrong-" + ("a" * 32)},
            )
            assert bad_csrf.status_code == 403
            cross_site = await cli.post(
                "/delete-account/request",
                headers={"Sec-Fetch-Site": "cross-site"},
                data={"email": "member@example.com", "csrf_token": csrf},
            )
            assert cross_site.status_code == 403
            bad_origin = await cli.post(
                "/delete-account/request",
                headers={"Origin": "https://evil.invalid"},
                data={"email": "member@example.com", "csrf_token": csrf},
            )
            assert bad_origin.status_code == 403

            # 4. Anti-enumeration: missing & active accounts return identical 202 body.
            req_missing = await cli.post(
                "/delete-account/request",
                data={"email": "nobody@example.com", "csrf_token": csrf},
            )
            req_owner = await cli.post(
                "/delete-account/request",
                data={"email": "owner@example.com", "csrf_token": csrf},
            )
            req_member = await cli.post(
                "/delete-account/request",
                data={"email": "member@example.com", "csrf_token": csrf},
            )
            assert req_missing.status_code == req_owner.status_code == req_member.status_code == 202
            assert (
                "If that email belongs to an active RiseCircle account" in req_missing.text
                and "If that email belongs to an active RiseCircle account" in req_owner.text
            )

            # Dispatch deletion OTP emails via worker job handler.
            with psycopg.connect(
                host="127.0.0.1",
                port=pg_port,
                dbname="rise_test",
                user="postgres",
                password=secret,
                autocommit=True,
            ) as conn:
                rows = conn.execute(
                    "SELECT event_id, stream, seq, kind, resource_id, version, occurred_at "
                    "FROM infra.outbox_events WHERE kind = 'identity.deletion_otp.requested'"
                ).fetchall()
            assert len(rows) == 2
            for row in rows:
                await deliver(
                    Event(
                        event_id=UUID(str(row[0])),
                        stream=UUID(str(row[1])),
                        seq=int(row[2]),
                        kind=str(row[3]),
                        resource_id=UUID(str(row[4])),
                        version=int(row[5]),
                        occurred_at=row[6],
                    )
                )
            codes = {
                rcpt: code for rcpt, code, purpose in mailer.sent if purpose == "account_deletion"
            }
            assert set(codes) == {"owner@example.com", "member@example.com"}

            # 5. Purpose isolation: deletion OTP fails password recovery verify endpoint.
            cross_purpose = await cli.post(
                "/v1/auth/password/verify",
                json={"email": "member@example.com", "code": codes["member@example.com"]},
            )
            assert cross_purpose.status_code == 401

            # 6. Owned circle blocker revealed only after valid OTP; session stays intact.
            wrong_otp = await cli.post(
                "/delete-account/verify",
                data={"email": "owner@example.com", "code": "000000", "csrf_token": csrf},
            )
            assert wrong_otp.status_code == 401

            owner_verify = await cli.post(
                "/delete-account/verify",
                data={
                    "email": "owner@example.com",
                    "code": codes["owner@example.com"],
                    "csrf_token": csrf,
                },
            )
            assert owner_verify.status_code == 409
            assert "Owned Circle" in owner_verify.text
            assert (await cli.get("/v1/me", headers=owner_hdr)).status_code == 200

            # 7. Unowned member verifies OTP -> checkbox required -> confirms -> receipt + revoke.
            member_verify = await cli.post(
                "/delete-account/verify",
                data={
                    "email": "member@example.com",
                    "code": codes["member@example.com"],
                    "csrf_token": csrf,
                },
            )
            assert member_verify.status_code == 200
            grant = _extract_input(member_verify.text, "deletion_grant")

            no_checkbox = await cli.post(
                "/delete-account/confirm",
                data={"deletion_grant": grant, "csrf_token": csrf},
            )
            assert no_checkbox.status_code == 422
            assert (await cli.get("/v1/me", headers=member_hdr)).status_code == 200

            confirmed = await cli.post(
                "/delete-account/confirm",
                data={
                    "deletion_grant": grant,
                    "confirm_irreversible": "yes",
                    "csrf_token": csrf,
                },
            )
            assert confirmed.status_code == 202
            receipt_token = _extract_receipt(confirmed.text)

            # Single-use grant replay denied.
            replay = await cli.post(
                "/delete-account/confirm",
                data={
                    "deletion_grant": grant,
                    "confirm_irreversible": "yes",
                    "csrf_token": csrf,
                },
            )
            assert replay.status_code == 401

            # Old session revoked immediately.
            assert (await cli.get("/v1/me", headers=member_hdr)).status_code == 401

            # 8. Header route GET /v1/erasure-status + preserved S64 route.
            assert (await cli.get("/v1/erasure-status")).status_code == 404
            assert (
                await cli.get(
                    "/v1/erasure-status", headers={"X-Erasure-Receipt": "invalid-token-value"}
                )
            ).status_code == 404

            hdr_pending = await cli.get(
                "/v1/erasure-status", headers={"X-Erasure-Receipt": receipt_token}
            )
            assert hdr_pending.status_code == 200
            assert hdr_pending.headers["cache-control"] == "no-store"
            assert hdr_pending.json()["status"] == "pending"
            req_id = UUID(hdr_pending.json()["request_id"])

            s64_pending = await cli.get(f"/v1/erasure/receipts/{receipt_token}")
            assert s64_pending.status_code == 200
            assert s64_pending.json()["status"] == "pending"

        # 9. Cascade runs idempotently to completed tombstone; header status updates.
        worker_db = Database("worker")
        try:
            async with worker_db.transaction() as session:
                assert await execute_erasure_cascade(session, request_id=req_id) == "completed"
                assert await execute_erasure_cascade(session, request_id=req_id) == "completed"
                purged = await session.execute(
                    text("SELECT erasure.purge_expired_web_deletion_grants(50)")
                )
                assert purged.scalar_one() == 0
        finally:
            await worker_db.engine.dispose()

        with psycopg.connect(
            host="127.0.0.1",
            port=pg_port,
            dbname="rise_test",
            user="postgres",
            password=secret,
            autocommit=True,
        ) as verify_admin:
            verify_admin.execute("SET ROLE rise_owner")
            tombstone_row = verify_admin.execute(
                "SELECT state FROM identity.principals WHERE id = %s", (member_pid,)
            ).fetchone()
            assert tombstone_row is not None and tombstone_row[0] == "tombstone"

        async with (
            app.router.lifespan_context(app),
            AsyncClient(transport=ASGITransport(app=app), base_url="http://localhost") as cli,
        ):
            hdr_done = await cli.get(
                "/v1/erasure-status", headers={"X-Erasure-Receipt": receipt_token}
            )
            assert hdr_done.status_code == 200
            assert hdr_done.json()["status"] == "completed"
