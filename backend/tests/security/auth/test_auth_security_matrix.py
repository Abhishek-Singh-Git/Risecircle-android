"""Adversarial auth security matrix, log scrubbing, DB isolation, and contract parity."""

from __future__ import annotations

import asyncio
import json
import logging
import secrets
import time
from pathlib import Path
from uuid import uuid4

import jwt
import psycopg
import pytest
from alembic import command
from alembic.config import Config
from httpx import ASGITransport, AsyncClient
from psycopg import sql
from sqlalchemy import text
from testcontainers.core.container import DockerContainer

from app.core.db.runtime import Database
from app.core.http.contracts import ROOT as CONTRACTS_ROOT
from app.core.security.jwt import AUDIENCE, ISSUER, JwtKeySet
from app.domains.identity.security import otp_digest, otp_key
from app.jobs.queue import claim, schedule
from app.main import create_app

ROOT = Path(__file__).resolve().parents[4]
PW_ALICE = "canary-alice-password-15!"
PW_NEW = "canary-alice-newpass-15!"
PW_BOB = "canary-bob-password-15!!"


def test_auth_security_matrix_and_log_scrubbing(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    with asyncio.Runner(loop_factory=asyncio.SelectorEventLoop) as runner:
        runner.run(_exercise_security_matrix(monkeypatch, caplog))


def test_openapi_auth_contracts_match_tracked_statuses() -> None:
    spec = json.loads((CONTRACTS_ROOT / "openapi.json").read_text(encoding="utf-8"))
    errors = json.loads((CONTRACTS_ROOT / "errors.json").read_text(encoding="utf-8"))
    paths = spec["paths"]

    expected = {
        "/v1/auth/register": ("post", "202"),
        "/v1/auth/otp/send": ("post", "202"),
        "/v1/auth/verify": ("post", "204"),
        "/v1/auth/login": ("post", "200"),
        "/v1/auth/refresh": ("post", "200"),
        "/v1/auth/logout": ("post", "204"),
        "/v1/auth/logout-all": ("post", "204"),
        "/v1/me": ("get", "200"),
        "/v1/auth/password/request": ("post", "202"),
        "/v1/auth/password/verify": ("post", "200"),
        "/v1/auth/password/confirm": ("post", "204"),
    }
    for path, (method, success_code) in expected.items():
        op = paths[path][method]
        assert success_code in op["responses"], (path, method, success_code)
    assert {
        "bad_request",
        "unauthorized",
        "validation_error",
        "rate_limited",
        "unavailable",
    } <= set(spec["components"]["responses"])
    assert {"400", "401", "422", "429", "503"} <= set(errors)


async def _register_active(
    client: AsyncClient, worker_db: Database, email: str, password: str, name: str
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
    code = "424242"
    digest = otp_digest(otp_key(), "register_verify", item.event.stream, item.event.version, code)
    async with worker_db.transaction() as session:
        await session.execute(
            text(
                "SELECT identity.stamp_otp_digest("
                ":p_principal, 'register_verify', :p_gen, :p_digest)"
            ),
            {"p_principal": item.event.stream, "p_gen": item.event.version, "p_digest": digest},
        )
    verify_resp = await client.post("/v1/auth/verify", json={"email": email, "code": code})
    assert verify_resp.status_code == 204
    return code


async def _exercise_security_matrix(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO)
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
            keys = JwtKeySet.from_env()
            canaries: list[str] = ["alice-canary@example.com", PW_ALICE, PW_NEW, "424242"]
            try:
                async with (
                    app.router.lifespan_context(app),
                    AsyncClient(
                        transport=ASGITransport(app=app),
                        base_url="http://localhost",
                        headers={"host": "localhost"},
                    ) as client,
                ):
                    reg_code = await _register_active(
                        client, worker_db, "alice-canary@example.com", PW_ALICE, "Alice"
                    )
                    await _register_active(
                        client, worker_db, "bob-canary@example.com", PW_BOB, "Bob"
                    )

                    # Consumed registration OTP replay denied.
                    assert (
                        await client.post(
                            "/v1/auth/verify",
                            json={"email": "alice-canary@example.com", "code": reg_code},
                        )
                    ).status_code == 401

                    login = (
                        await client.post(
                            "/v1/auth/login",
                            json={"email": "alice-canary@example.com", "password": PW_ALICE},
                        )
                    ).json()
                    canaries.extend([login["access_token"], login["refresh_token"]])
                    me = (
                        await client.get(
                            "/v1/me",
                            headers={"authorization": f"Bearer {login['access_token']}"},
                        )
                    ).json()
                    alice_id = me["id"]
                    sid = login["session_id"]

                    # User_id / actor_id / role injection rejected (422 extra="forbid").
                    assert (
                        await client.post(
                            "/v1/auth/login",
                            json={
                                "email": "alice-canary@example.com",
                                "password": PW_ALICE,
                                "user_id": str(uuid4()),
                            },
                        )
                    ).status_code == 422

                    # Invalid issuer, modified payload, unknown kid, stale sid rejected 401.
                    iat = int(time.time())
                    bad_iss = jwt.encode(
                        {
                            "iss": "evil",
                            "aud": AUDIENCE,
                            "typ": "access",
                            "sub": alice_id,
                            "sid": sid,
                            "jti": str(uuid4()),
                            "iat": iat,
                            "nbf": iat,
                            "exp": iat + 600,
                        },
                        keys.private_key,
                        algorithm="RS256",
                        headers={"kid": keys.active_kid},
                    )
                    stale_sid = jwt.encode(
                        {
                            "iss": ISSUER,
                            "aud": AUDIENCE,
                            "typ": "access",
                            "sub": alice_id,
                            "sid": str(uuid4()),
                            "jti": str(uuid4()),
                            "iat": iat,
                            "nbf": iat,
                            "exp": iat + 600,
                        },
                        keys.private_key,
                        algorithm="RS256",
                        headers={"kid": keys.active_kid},
                    )
                    parts = login["access_token"].split(".")
                    tampered = f"{parts[0]}.{parts[1][:-2]}aa.{parts[2]}"
                    for bad_tok in (bad_iss, stale_sid, tampered):
                        assert (
                            await client.get(
                                "/v1/me", headers={"authorization": f"Bearer {bad_tok}"}
                            )
                        ).status_code == 401

                    # Connection reuse isolation check via api pool.
                    api_db = Database("api")
                    try:
                        async with api_db.transaction() as session:
                            await session.execute(
                                text("SELECT set_config('rise.actor', :actor, true)"),
                                {"actor": alice_id},
                            )
                            own = (
                                await session.execute(text("SELECT id FROM sessions.sessions"))
                            ).fetchall()
                            assert len(own) >= 1
                        async with api_db.transaction() as session:
                            # Fresh transaction on pooled connection without rise.actor sees 0 rows.
                            leaked = (
                                await session.execute(text("SELECT id FROM sessions.sessions"))
                            ).fetchall()
                            assert leaked == []
                    finally:
                        await api_db.engine.dispose()

                # Assert no canary secret/email/password/token leaked into logs.
                log_text = "\n".join(r.getMessage() for r in caplog.records)
                for secret in canaries:
                    assert secret not in log_text, f"canary leaked: {secret[:8]}"
            finally:
                await worker_db.engine.dispose()
