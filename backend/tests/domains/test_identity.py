"""Unit and adapter tests for S10 identity domain."""

from __future__ import annotations

import asyncio
import secrets
from typing import Any
from uuid import uuid4

import pytest
from fastapi import HTTPException
from pydantic import ValidationError

from app.adapters.mail.port import MailDeliveryError
from app.adapters.mail.ses import SesMailAdapter
from app.adapters.mail.smtp import SmtpMailAdapter
from app.domains.identity.security import (
    generate_otp,
    hash_password,
    normalize_email,
    otp_digest,
    validate_password,
    validate_zone,
    verify_password,
)
from app.domains.identity.wire import RegisterRequest


def test_email_normalization_and_validation() -> None:
    assert normalize_email("  Alice.Test+1@Example.COM ") == "alice.test+1@example.com"
    for bad in ("", "not-an-email", "a@" + "x" * 255 + ".com"):
        with pytest.raises(HTTPException) as exc:
            normalize_email(bad)
        assert exc.value.status_code == 422


def test_password_bounds_and_argon2id_unchanged() -> None:
    for bad in ("short-14-chars", "x" * 129):
        with pytest.raises(HTTPException) as exc:
            validate_password(bad)
        assert exc.value.status_code == 422

    # Leading/trailing spaces are preserved verbatim, never trimmed.
    spaced = "  correct horse battery staple  "
    assert validate_password(spaced) == spaced

    async def check() -> None:
        digest = await hash_password(spaced)
        assert digest.startswith("$argon2id$v=19$m=65536,t=3,p=1$")
        assert await verify_password(digest, spaced)
        assert not await verify_password(digest, spaced.strip())

    asyncio.run(check())


def test_zone_and_register_dto_rules() -> None:
    assert validate_zone("Asia/Kolkata") == "Asia/Kolkata"
    assert validate_zone("UTC") == "UTC"
    for bad_zone in ("Mars/Olympus", "localtime", ""):
        with pytest.raises(HTTPException) as exc:
            validate_zone(bad_zone)
        assert exc.value.status_code == 422

    with pytest.raises(ValidationError):
        RegisterRequest.model_validate(
            {
                "email": "user@example.com",
                "password": "long-enough-password-15",
                "display_name": "Alice",
                "zone": "UTC",
                "terms_version": "v1",
                "adult_confirmed": False,
            }
        )
    with pytest.raises(ValidationError):
        RegisterRequest.model_validate(
            {
                "email": "user@example.com",
                "password": "long-enough-password-15",
                "display_name": "   ",
                "zone": "UTC",
                "terms_version": "v1",
                "adult_confirmed": True,
            }
        )


def test_purpose_bound_otp_digest() -> None:
    key = secrets.token_bytes(32)
    principal = uuid4()
    code = generate_otp()
    assert len(code) == 6 and code.isdigit()
    d1 = otp_digest(key, "register_verify", principal, 1, code)
    d2 = otp_digest(key, "register_verify", principal, 2, code)
    d3 = otp_digest(key, "password_reset", principal, 1, code)
    assert len(d1) == 32 and d1 != d2 and d1 != d3


def test_mail_adapters_ses_and_smtp_sanitized() -> None:
    sent: list[dict[str, Any]] = []

    class FakeSesClient:
        def send_email(self, **kwargs: Any) -> None:
            sent.append(kwargs)

    class BrokenSesClient:
        def send_email(self, **kwargs: Any) -> None:
            raise RuntimeError("secret-recipient-canary@example.com")

    async def check() -> None:
        ses = SesMailAdapter(
            region="us-east-1", sender="no-reply@example.com", client=FakeSesClient()
        )
        await ses.send_otp("user@example.com", "123456", "register_verify")
        assert len(sent) == 1
        assert sent[0]["Destination"]["ToAddresses"] == ["user@example.com"]

        broken = SesMailAdapter(
            region="us-east-1", sender="no-reply@example.com", client=BrokenSesClient()
        )
        with pytest.raises(MailDeliveryError) as err:
            await broken.send_otp("user@example.com", "123456", "register_verify")
        assert "canary" not in str(err.value)

        smtp = SmtpMailAdapter(host="127.0.0.1", port=1)
        with pytest.raises(MailDeliveryError):
            await smtp.send_otp("user@example.com", "123456", "register_verify")

    asyncio.run(check())
