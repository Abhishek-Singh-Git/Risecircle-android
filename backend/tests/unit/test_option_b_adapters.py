from __future__ import annotations

import secrets

import httpx
import pytest
from redis.asyncio.connection import SSLConnection

from app.adapters.mail.port import MailDeliveryError, build_mail_adapter
from app.adapters.mail.resend import ResendMailAdapter
from app.adapters.redis.windows import connect
from app.core.config import ConfigurationError, Environment
from app.core.db.runtime import database_url


def test_database_url_option_b_stage_and_prod_invariants(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    secret = secrets.token_hex(16)
    monkeypatch.setenv("DB_HOST", "pg.railway.internal.example.com")
    monkeypatch.setenv("DB_PORT", "5432")
    monkeypatch.setenv("DB_API_PASSWORD", secret)
    monkeypatch.setenv("DB_MIGRATOR_PASSWORD", secret)

    # Stage allows custom DB_NAME and sslmode=require, default verify-full
    monkeypatch.setenv("APP_ENV", "stage")
    monkeypatch.setenv("DB_NAME", "railway_stage")
    monkeypatch.delenv("DB_SSLMODE", raising=False)
    url = database_url("api")
    assert url.database == "railway_stage"
    assert url.query["sslmode"] == "verify-full"

    monkeypatch.setenv("DB_SSLMODE", "require")
    assert database_url("api").query["sslmode"] == "require"

    for bad_ssl in ("disable", "prefer", "allow", "verify-ca"):
        monkeypatch.setenv("DB_SSLMODE", bad_ssl)
        with pytest.raises(ConfigurationError):
            database_url("api")

    # Invalid DB_NAME rejected
    monkeypatch.setenv("DB_SSLMODE", "require")
    monkeypatch.setenv("DB_NAME", "bad-name;drop")
    with pytest.raises(ConfigurationError):
        database_url("api")

    # migrator forbidden in stage/prod
    monkeypatch.setenv("DB_NAME", "rise_stage")
    with pytest.raises(ConfigurationError):
        database_url("migrator")

    # Prod enforces verify-full only
    monkeypatch.setenv("APP_ENV", "prod")
    monkeypatch.setenv("APP_SECRET", secrets.token_hex(32))
    monkeypatch.setenv("DB_NAME", "rise_prod")
    monkeypatch.setenv("DB_SSLMODE", "require")
    with pytest.raises(ConfigurationError):
        database_url("api")
    monkeypatch.setenv("DB_SSLMODE", "verify-full")
    assert database_url("api").query["sslmode"] == "verify-full"


@pytest.mark.asyncio
async def test_redis_custom_host_opt_in_and_username(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("REDIS_HOST", "redis.example.com")
    monkeypatch.setenv("REDIS_PORT", "6380")
    monkeypatch.setenv("REDIS_PASSWORD", secrets.token_hex(16))
    monkeypatch.setenv("REDIS_USERNAME", "default")
    monkeypatch.delenv("REDIS_ALLOW_CUSTOM_HOST", raising=False)

    # Strict default still rejects non-upstash hosts
    with pytest.raises(ConfigurationError):
        connect(Environment.STAGE)

    monkeypatch.setenv("REDIS_ALLOW_CUSTOM_HOST", "true")
    for bad_host in ("127.0.0.1", "10.0.0.5", "localhost", "cache.local", "bad.localhost"):
        monkeypatch.setenv("REDIS_HOST", bad_host)
        with pytest.raises(ConfigurationError):
            connect(Environment.STAGE)

    monkeypatch.setenv("REDIS_HOST", "redis.example.com")
    async with connect(Environment.STAGE) as client:
        pool = client.connection_pool
        assert pool.connection_class is SSLConnection
        assert pool.connection_kwargs["ssl_cert_reqs"] == "required"
        assert pool.connection_kwargs["ssl_check_hostname"] is True
        assert pool.connection_kwargs["username"] == "default"


@pytest.mark.asyncio
async def test_resend_mail_adapter_and_factory(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[httpx.Request] = []

    def ok_handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={"id": "msg_1"})

    adapter = ResendMailAdapter(
        api_key="re_test_key",
        sender="noreply@example.com",
        transport=httpx.MockTransport(ok_handler),
    )
    await adapter.send_otp("user@example.com", "123456", "register_verify")
    assert len(seen) == 1
    assert seen[0].headers["authorization"] == "Bearer re_test_key"

    def fail_handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, text="user@example.com 123456 secret")

    failing = ResendMailAdapter(
        api_key="re_test_key",
        sender="noreply@example.com",
        transport=httpx.MockTransport(fail_handler),
    )
    with pytest.raises(MailDeliveryError) as exc_info:
        await failing.send_otp("user@example.com", "123456", "register_verify")
    assert "user@example.com" not in str(exc_info.value)
    assert "123456" not in str(exc_info.value)

    monkeypatch.setenv("APP_ENV", "stage")
    monkeypatch.setenv("MAIL_ADAPTER", "resend")
    monkeypatch.delenv("RESEND_API_KEY", raising=False)
    monkeypatch.setenv("MAIL_FROM", "noreply@example.com")
    with pytest.raises(ConfigurationError):
        build_mail_adapter()

    monkeypatch.setenv("RESEND_API_KEY", "re_test_key")
    built = build_mail_adapter()
    assert isinstance(built, ResendMailAdapter)

    monkeypatch.setenv("MAIL_ADAPTER", "smtp")
    with pytest.raises(ConfigurationError):
        build_mail_adapter()
