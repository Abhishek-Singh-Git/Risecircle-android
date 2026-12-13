"""Opaque refresh token generation and keyed digest helpers."""

from __future__ import annotations

import hmac
import os
import re
import secrets
from functools import lru_cache

from app.core.config import ConfigurationError, Environment, load_settings


@lru_cache(maxsize=1)
def _ephemeral_refresh_key() -> bytes:
    return secrets.token_bytes(32)


def refresh_hmac_key() -> bytes:
    settings = load_settings()
    raw = os.getenv("REFRESH_HMAC_KEY", "").strip()
    if not raw:
        if settings.environment in (Environment.STAGE, Environment.PROD):
            raise ConfigurationError("missing REFRESH_HMAC_KEY")
        return _ephemeral_refresh_key()
    if (
        not re.fullmatch("[a-fA-F0-9]{64}", raw)
        or re.fullmatch(r"(.+)\1+", raw, re.I)
        or raw.lower() == os.getenv("APP_SECRET", "").lower()
        or raw.lower() == os.getenv("LIMIT_HMAC_KEY", "").lower()
    ):
        raise ConfigurationError("invalid REFRESH_HMAC_KEY")
    return bytes.fromhex(raw)


def generate_refresh_token() -> str:
    return secrets.token_urlsafe(32)


def refresh_digest(token: str) -> bytes:
    return hmac.digest(
        refresh_hmac_key(),
        b"rise.refresh.v1\0" + token.encode("utf-8"),
        "sha256",
    )
