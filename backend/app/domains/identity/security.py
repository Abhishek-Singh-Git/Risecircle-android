"""Identity password hashing, normalization, and purpose-bound OTP digests."""

from __future__ import annotations

import asyncio
import hmac
import os
import re
import secrets
from concurrent.futures import ThreadPoolExecutor
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError, available_timezones

from argon2 import PasswordHasher, Type
from argon2.exceptions import VerifyMismatchError
from email_validator import EmailNotValidError, validate_email
from fastapi import HTTPException

from app.core.config import ConfigurationError

_HASHER = PasswordHasher(
    time_cost=3,
    memory_cost=65536,
    parallelism=1,
    hash_len=32,
    salt_len=16,
    type=Type.ID,
)
_POOL = ThreadPoolExecutor(max_workers=2, thread_name_prefix="rise-argon2")
_ZONES = frozenset(z for z in available_timezones() if z != "localtime")


def normalize_email(raw: str) -> str:
    candidate = raw.strip()
    if not candidate or len(candidate) > 254:
        raise HTTPException(422)
    try:
        info = validate_email(candidate, check_deliverability=False)
    except EmailNotValidError:
        raise HTTPException(422) from None
    normalized = info.normalized.lower()
    if len(normalized) > 254:
        raise HTTPException(422)
    return normalized


def validate_password(password: str) -> str:
    """Validate password length without trimming or normalizing characters."""
    if not 15 <= len(password) <= 128:
        raise HTTPException(422)
    return password


def validate_zone(zone: str) -> str:
    if zone not in _ZONES:
        raise HTTPException(422)
    try:
        ZoneInfo(zone)
    except ZoneInfoNotFoundError:
        raise HTTPException(422) from None
    return zone


async def hash_password(password: str) -> str:
    validate_password(password)
    loop = asyncio.get_running_loop()
    async with asyncio.timeout(5):
        return await loop.run_in_executor(_POOL, _HASHER.hash, password)


async def verify_password(stored_hash: str, password: str) -> bool:
    loop = asyncio.get_running_loop()

    def _check() -> bool:
        try:
            return _HASHER.verify(stored_hash, password)
        except VerifyMismatchError:
            return False

    async with asyncio.timeout(5):
        return await loop.run_in_executor(_POOL, _check)


def otp_key() -> bytes:
    raw = os.getenv("OTP_HMAC_KEY", "")
    if (
        not re.fullmatch("[a-fA-F0-9]{64}", raw)
        or re.fullmatch(r"(.+)\1+", raw, re.I)
        or raw.lower()
        in {os.getenv("APP_SECRET", "").lower(), os.getenv("LIMIT_HMAC_KEY", "").lower()}
    ):
        raise ConfigurationError("invalid OTP_HMAC_KEY")
    return bytes.fromhex(raw)


def generate_otp() -> str:
    return f"{secrets.randbelow(1_000_000):06d}"


def otp_digest(key: bytes, purpose: str, principal_id: UUID, generation: int, code: str) -> bytes:
    if len(key) < 32 or not re.fullmatch(r"[0-9]{6}", code):
        raise ValueError("invalid otp digest input")
    message = f"rise.otp.v1\0{purpose}\0{principal_id}\0{generation}\0{code}".encode()
    return hmac.digest(key, message, "sha256")
