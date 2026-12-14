"""Token fingerprinting and symmetric encryption for device push tokens."""

from __future__ import annotations

import base64
import hashlib
import hmac
import os

from cryptography.fernet import Fernet
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from app.core.config import ConfigurationError, Environment, load_settings

_DEV_FALLBACK_SEED = b"risecircle-local-test-push-token-seed-v1"


def _secret_material() -> bytes:
    explicit = os.getenv("PUSH_TOKEN_KEY")
    if explicit:
        return explicit.encode("utf-8")
    settings = load_settings()
    if settings.app_secret:
        return bytes.fromhex(settings.app_secret)
    if settings.environment in {Environment.LOCAL, Environment.TEST}:
        return _DEV_FALLBACK_SEED
    raise ConfigurationError("PUSH_TOKEN_KEY or APP_SECRET required for device token protection")


def _fernet() -> Fernet:
    derived = HKDF(
        algorithm=hashes.SHA256(),
        length=32,
        salt=b"risecircle-devices-v1",
        info=b"push-token-fernet",
    ).derive(_secret_material())
    return Fernet(base64.urlsafe_b64encode(derived))


def token_fingerprint(raw_token: str) -> bytes:
    """Deterministic 32-byte keyed digest for uniqueness without storing plaintext."""
    key = HKDF(
        algorithm=hashes.SHA256(),
        length=32,
        salt=b"risecircle-devices-v1",
        info=b"push-token-fp",
    ).derive(_secret_material())
    return hmac.new(key, raw_token.encode("utf-8"), hashlib.sha256).digest()


def encrypt_token(raw_token: str) -> bytes:
    return _fernet().encrypt(raw_token.encode("utf-8"))


def decrypt_token(ciphertext: bytes) -> str:
    return _fernet().decrypt(ciphertext).decode("utf-8")
