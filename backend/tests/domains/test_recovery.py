"""Unit tests for S12 recovery DTOs, reset grant digests, and password bounds."""

from __future__ import annotations

import secrets

import pytest
from fastapi import HTTPException
from pydantic import ValidationError

from app.core.config import ConfigurationError
from app.domains.identity.recovery.service import generate_reset_grant, reset_grant_digest
from app.domains.identity.recovery.wire import (
    PasswordResetConfirmRequest,
    PasswordResetVerifyRequest,
    ResetGrantResponse,
)


def test_reset_grant_digest_and_bounds(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("OTP_HMAC_KEY", secrets.token_hex(32))

    g1 = generate_reset_grant()
    g2 = generate_reset_grant()
    assert g1 != g2 and len(g1) >= 40
    assert len(reset_grant_digest(g1)) == 32
    assert reset_grant_digest(g1) == reset_grant_digest(g1)
    assert reset_grant_digest(g1) != reset_grant_digest(g2)

    # Response TTL bounded <= 300s (5 min).
    assert ResetGrantResponse(reset_grant=g1, expires_in=300).expires_in == 300
    with pytest.raises(ValidationError):
        ResetGrantResponse(reset_grant=g1, expires_in=301)

    # Verify code must be 6 digits.
    with pytest.raises(ValidationError):
        PasswordResetVerifyRequest(email="user@example.com", code="12345")
    with pytest.raises(ValidationError):
        PasswordResetVerifyRequest(email="user@example.com", code="12345a")

    # Confirm requires 15..128 password.
    with pytest.raises(ValidationError):
        PasswordResetConfirmRequest(reset_grant=g1, new_password="short")  # noqa: S106

    # Prod fails closed without OTP_HMAC_KEY.
    monkeypatch.setenv("APP_ENV", "prod")
    monkeypatch.setenv("APP_SECRET", secrets.token_hex(32))
    monkeypatch.delenv("OTP_HMAC_KEY", raising=False)
    with pytest.raises(ConfigurationError):
        reset_grant_digest(g1)


def test_password_reset_verify_requires_six_digits() -> None:
    req = PasswordResetVerifyRequest(email="  Alice@Example.COM ", code="012345")
    assert req.code == "012345"
    with pytest.raises(HTTPException):
        from app.domains.identity.security import normalize_email

        normalize_email("not-an-email")
