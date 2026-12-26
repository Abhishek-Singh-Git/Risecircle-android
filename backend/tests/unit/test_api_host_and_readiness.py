from __future__ import annotations

import secrets

import pytest
from pydantic import ValidationError

from app.main import HttpSettings, create_app


def test_http_host_accepts_double_hyphen_labels_and_rejects_invalid() -> None:
    assert HttpSettings(http_host="localhost").http_host == "localhost"
    assert (
        HttpSettings(http_host="p01--api--4kmnhgcqf22h.code.run").http_host
        == "p01--api--4kmnhgcqf22h.code.run"
    )
    assert HttpSettings(http_host="api-stage.example.com").http_host == "api-stage.example.com"
    for bad in (
        "",
        "*",
        "-bad.example.com",
        "bad-.example.com",
        "bad..example.com",
        "https://api.example.com",
        "api.example.com:8000",
        "api.example.com/path",
    ):
        with pytest.raises(ValidationError):
            HttpSettings(http_host=bad)


@pytest.mark.asyncio
async def test_stage_api_startup_requires_otp_and_refresh_keys(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("APP_ENV", "stage")
    monkeypatch.setenv("APP_SECRET", secrets.token_hex(32))
    monkeypatch.setenv("LIMIT_HMAC_KEY", secrets.token_hex(32))
    monkeypatch.setenv("DB_HOST", "db.example.com")
    monkeypatch.setenv("DB_PORT", "5432")
    monkeypatch.setenv("DB_API_PASSWORD", secrets.token_hex(16))
    monkeypatch.setenv("REDIS_HOST", "test.upstash.io")
    monkeypatch.setenv("REDIS_PASSWORD", secrets.token_hex(16))
    monkeypatch.setenv("SAFETY_LIMIT_PER_MINUTE", "120")
    monkeypatch.delenv("DB_MIGRATOR_PASSWORD", raising=False)
    monkeypatch.delenv("POSTGRES_PASSWORD", raising=False)
    monkeypatch.delenv("OTP_HMAC_KEY", raising=False)
    monkeypatch.delenv("REFRESH_HMAC_KEY", raising=False)

    app_missing_otp = create_app()
    with pytest.raises(RuntimeError, match="service startup failed"):
        async with app_missing_otp.router.lifespan_context(app_missing_otp):
            pass

    monkeypatch.setenv("OTP_HMAC_KEY", secrets.token_hex(32))
    app_missing_refresh = create_app()
    with pytest.raises(RuntimeError, match="service startup failed"):
        async with app_missing_refresh.router.lifespan_context(app_missing_refresh):
            pass
