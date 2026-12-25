"""RS256 access token issuance and fail-closed verification."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from functools import lru_cache
from typing import Any
from uuid import UUID, uuid4

import jwt
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives.asymmetric.rsa import RSAPrivateKey, RSAPublicKey
from fastapi import HTTPException

from app.core.config import ConfigurationError, Environment, load_settings

ISSUER = "risecircle"
AUDIENCE = "risecircle-api"
TOKEN_TYPE = "access"  # noqa: S105
ACCESS_TTL_SECONDS = 600
MAX_CLOCK_SKEW_SECONDS = 30
_MIN_RSA_BITS = 2048


@dataclass(frozen=True, slots=True)
class VerifiedClaims:
    subject: UUID
    session_id: UUID
    jti: UUID
    kid: str


@lru_cache(maxsize=1)
def _ephemeral_test_key() -> tuple[str, RSAPrivateKey, RSAPublicKey]:
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    return "local-1", private_key, private_key.public_key()


def _parse_private_key(pem: str) -> RSAPrivateKey:
    normalized = pem.replace("\\n", "\n") if "\\n" in pem else pem
    try:
        key = serialization.load_pem_private_key(normalized.encode("utf-8"), password=None)
    except Exception:
        raise ConfigurationError("invalid JWT private key") from None
    if not isinstance(key, RSAPrivateKey) or key.key_size < _MIN_RSA_BITS:
        raise ConfigurationError("invalid JWT private key")
    return key


def _parse_public_key(pem: str) -> RSAPublicKey:
    normalized = pem.replace("\\n", "\n") if "\\n" in pem else pem
    try:
        key = serialization.load_pem_public_key(normalized.encode("utf-8"))
    except Exception:
        raise ConfigurationError("invalid JWT public key") from None
    if not isinstance(key, RSAPublicKey) or key.key_size < _MIN_RSA_BITS:
        raise ConfigurationError("invalid JWT public key")
    return key


def _parse_uuid(value: object) -> UUID:
    if not isinstance(value, str):
        raise ValueError("invalid uuid claim")
    parsed = UUID(value)
    if parsed.int == 0 or str(parsed) != value.lower():
        raise ValueError("invalid uuid claim")
    return parsed


@dataclass(frozen=True, slots=True)
class JwtKeySet:
    active_kid: str
    private_key: RSAPrivateKey
    public_keys: dict[str, RSAPublicKey]

    @classmethod
    def from_env(cls) -> JwtKeySet:
        settings = load_settings()
        active_kid = os.getenv("JWT_ACTIVE_KID", "").strip()
        private_pem = os.getenv("JWT_PRIVATE_KEY", "").strip()
        public_raw = os.getenv("JWT_PUBLIC_KEYS", "").strip()

        if not active_kid and not private_pem and not public_raw:
            if settings.environment in (Environment.STAGE, Environment.PROD):
                raise ConfigurationError("missing JWT key configuration")
            kid, priv, pub = _ephemeral_test_key()
            return cls(active_kid=kid, private_key=priv, public_keys={kid: pub})

        if not active_kid or not private_pem or not public_raw:
            raise ConfigurationError("incomplete JWT key configuration")
        private_key = _parse_private_key(private_pem)
        try:
            raw_map = json.loads(public_raw)
        except json.JSONDecodeError:
            raise ConfigurationError("invalid JWT_PUBLIC_KEYS JSON") from None
        if not isinstance(raw_map, dict) or not raw_map:
            raise ConfigurationError("invalid JWT_PUBLIC_KEYS map")
        public_keys: dict[str, RSAPublicKey] = {}
        for k, v in raw_map.items():
            if not isinstance(k, str) or not k.strip() or not isinstance(v, str):
                raise ConfigurationError("invalid JWT_PUBLIC_KEYS entry")
            public_keys[k] = _parse_public_key(v)
        if active_kid not in public_keys:
            raise ConfigurationError("active kid missing from JWT_PUBLIC_KEYS")
        return cls(active_kid=active_kid, private_key=private_key, public_keys=public_keys)

    def issue_access(
        self,
        subject: UUID,
        session_id: UUID,
        *,
        now: datetime | None = None,
        jti: UUID | None = None,
        ttl_seconds: int = ACCESS_TTL_SECONDS,
    ) -> tuple[str, int]:
        issued = now or datetime.now(UTC)
        iat = int(issued.timestamp())
        token_jti = jti or uuid4()
        payload: dict[str, Any] = {
            "iss": ISSUER,
            "aud": AUDIENCE,
            "typ": TOKEN_TYPE,
            "sub": str(subject),
            "sid": str(session_id),
            "jti": str(token_jti),
            "iat": iat,
            "nbf": iat,
            "exp": iat + ttl_seconds,
        }
        encoded = jwt.encode(
            payload,
            self.private_key,
            algorithm="RS256",
            headers={"kid": self.active_kid, "typ": "JWT"},
        )
        return encoded, ttl_seconds

    def verify_access(self, token: str, *, now: datetime | None = None) -> VerifiedClaims:
        if not token or len(token) > 4096 or any(ch.isspace() for ch in token):
            raise HTTPException(401)
        try:
            header = jwt.get_unverified_header(token)
        except jwt.PyJWTError:
            raise HTTPException(401) from None
        if header.get("alg") != "RS256":
            raise HTTPException(401)
        kid = header.get("kid")
        if not isinstance(kid, str) or kid not in self.public_keys:
            raise HTTPException(401)
        public_key = self.public_keys[kid]
        try:
            payload = jwt.decode(
                token,
                key=public_key,
                algorithms=["RS256"],
                issuer=ISSUER,
                audience=AUDIENCE,
                leeway=timedelta(seconds=MAX_CLOCK_SKEW_SECONDS),
                options={
                    "require": ["iss", "aud", "typ", "sub", "sid", "jti", "iat", "nbf", "exp"],
                    "verify_exp": now is None,
                    "verify_nbf": now is None,
                },
            )
        except jwt.PyJWTError:
            raise HTTPException(401) from None
        if payload.get("typ") != TOKEN_TYPE:
            raise HTTPException(401)
        iat = payload.get("iat")
        nbf = payload.get("nbf")
        exp = payload.get("exp")
        if (
            type(iat) is not int
            or type(nbf) is not int
            or type(exp) is not int
            or exp <= iat
            or exp - iat > ACCESS_TTL_SECONDS
        ):
            raise HTTPException(401)
        if now is not None:
            now_ts = int(now.timestamp())
            if now_ts < nbf - MAX_CLOCK_SKEW_SECONDS or now_ts > exp + MAX_CLOCK_SKEW_SECONDS:
                raise HTTPException(401)
        try:
            sub_id = _parse_uuid(payload.get("sub"))
            sid_id = _parse_uuid(payload.get("sid"))
            jti_id = _parse_uuid(payload.get("jti"))
        except ValueError:
            raise HTTPException(401) from None
        return VerifiedClaims(subject=sub_id, session_id=sid_id, jti=jti_id, kid=kid)
