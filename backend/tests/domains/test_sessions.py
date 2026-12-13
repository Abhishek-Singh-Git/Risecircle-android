"""Unit tests for RS256 JWT verification, adversarial claims, key overlap, and refresh tokens."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import HTTPException

from app.core.config import ConfigurationError
from app.core.security.jwt import (
    ACCESS_TTL_SECONDS,
    AUDIENCE,
    ISSUER,
    JwtKeySet,
)
from app.domains.sessions.security import generate_refresh_token, refresh_digest


def _rsa_pem_pair() -> tuple[str, str]:
    priv = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    priv_pem = priv.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    ).decode("utf-8")
    pub_pem = (
        priv.public_key()
        .public_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PublicFormat.SubjectPublicKeyInfo,
        )
        .decode("utf-8")
    )
    return priv_pem, pub_pem


def test_adversarial_jwt_claims(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.delenv("JWT_ACTIVE_KID", raising=False)
    monkeypatch.delenv("JWT_PRIVATE_KEY", raising=False)
    monkeypatch.delenv("JWT_PUBLIC_KEYS", raising=False)

    keys = JwtKeySet.from_env()
    sub = uuid4()
    sid = uuid4()
    now = datetime(2026, 12, 13, 12, 0, 0, tzinfo=UTC)
    token, ttl = keys.issue_access(sub, sid, now=now)
    assert ttl == ACCESS_TTL_SECONDS

    claims = keys.verify_access(token, now=now)
    assert claims.subject == sub
    assert claims.session_id == sid
    assert claims.kid == keys.active_kid

    # Clock skew <= 30s accepted; > 30s rejected.
    assert keys.verify_access(token, now=now + timedelta(seconds=ttl + 30)).subject == sub
    assert keys.verify_access(token, now=now - timedelta(seconds=30)).subject == sub
    for bad_now in (now + timedelta(seconds=ttl + 31), now - timedelta(seconds=31)):
        with pytest.raises(HTTPException) as err:
            keys.verify_access(token, now=bad_now)
        assert err.value.status_code == 401

    # Adversarial claims & headers.
    iat = int(now.timestamp())
    base_payload = {
        "iss": ISSUER,
        "aud": AUDIENCE,
        "typ": "access",
        "sub": str(sub),
        "sid": str(sid),
        "jti": str(uuid4()),
        "iat": iat,
        "nbf": iat,
        "exp": iat + 600,
    }

    def _enc(
        pl: dict[str, object],
        *,
        alg: str = "RS256",
        key: object = keys.private_key,
        kid: str = keys.active_kid,
    ) -> str:
        return jwt.encode(pl, key, algorithm=alg, headers={"kid": kid})  # type: ignore[arg-type]

    bad_tokens = [
        "",
        "   ",
        token + " extra",
        "x" * 4097,
        _enc(base_payload, alg="none", key=""),
        _enc(base_payload, alg="HS256", key="shared-secret-key-at-least-32-bytes!"),
        _enc(base_payload, kid="unknown-kid"),
        _enc({**base_payload, "iss": "evil"}),
        _enc({**base_payload, "aud": "other"}),
        _enc({**base_payload, "typ": "refresh"}),
        _enc({**base_payload, "exp": iat + 601}),
        _enc({**base_payload, "sub": "not-a-uuid"}),
        _enc({**base_payload, "sid": "00000000-0000-0000-0000-000000000000"}),
    ]
    for missing_key in ("iss", "aud", "typ", "sub", "sid", "jti", "iat", "nbf", "exp"):
        stripped = {k: v for k, v in base_payload.items() if k != missing_key}
        bad_tokens.append(_enc(stripped))

    for bad in bad_tokens:
        with pytest.raises(HTTPException) as err:
            keys.verify_access(bad, now=now)
        assert err.value.status_code == 401

    # Extra role/admin claims are ignored and never elevate actor.
    with_admin = jwt.encode(
        {**base_payload, "role": "admin", "admin": True},
        keys.private_key,
        algorithm="RS256",
        headers={"kid": keys.active_kid},
    )
    verified = keys.verify_access(with_admin, now=now)
    assert verified.subject == sub
    assert not hasattr(verified, "role")


def test_key_overlap_and_prod_fail_closed(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APP_ENV", "test")
    priv1, pub1 = _rsa_pem_pair()
    priv2, pub2 = _rsa_pem_pair()

    monkeypatch.setenv("JWT_ACTIVE_KID", "k1")
    monkeypatch.setenv("JWT_PRIVATE_KEY", priv1)
    monkeypatch.setenv("JWT_PUBLIC_KEYS", json.dumps({"k1": pub1}))
    keys1 = JwtKeySet.from_env()
    sub, sid = uuid4(), uuid4()
    token_k1, _ = keys1.issue_access(sub, sid)

    # Rotate active key to k2 while keeping k1 in public_keys (overlap window).
    monkeypatch.setenv("JWT_ACTIVE_KID", "k2")
    monkeypatch.setenv("JWT_PRIVATE_KEY", priv2)
    monkeypatch.setenv("JWT_PUBLIC_KEYS", json.dumps({"k1": pub1, "k2": pub2}))
    keys_overlap = JwtKeySet.from_env()
    assert keys_overlap.verify_access(token_k1).kid == "k1"
    token_k2, _ = keys_overlap.issue_access(sub, sid)
    assert keys_overlap.verify_access(token_k2).kid == "k2"

    # Retire k1: k1 token fails, k2 token continues to verify.
    monkeypatch.setenv("JWT_PUBLIC_KEYS", json.dumps({"k2": pub2}))
    keys_k2_only = JwtKeySet.from_env()
    with pytest.raises(HTTPException) as err:
        keys_k2_only.verify_access(token_k1)
    assert err.value.status_code == 401
    assert keys_k2_only.verify_access(token_k2).kid == "k2"

    # Prod fails closed without explicit keys.
    monkeypatch.setenv("APP_ENV", "prod")
    monkeypatch.setenv("APP_SECRET", "ab" * 32)
    monkeypatch.delenv("JWT_ACTIVE_KID", raising=False)
    monkeypatch.delenv("JWT_PRIVATE_KEY", raising=False)
    monkeypatch.delenv("JWT_PUBLIC_KEYS", raising=False)
    monkeypatch.delenv("REFRESH_HMAC_KEY", raising=False)
    with pytest.raises(ConfigurationError):
        JwtKeySet.from_env()
    with pytest.raises(ConfigurationError):
        refresh_digest("some-token")


def test_refresh_token_digest(monkeypatch: pytest.MonkeyPatch) -> None:
    import secrets

    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("REFRESH_HMAC_KEY", secrets.token_hex(32))
    t1 = generate_refresh_token()
    t2 = generate_refresh_token()
    assert t1 != t2 and len(t1) >= 40
    assert len(refresh_digest(t1)) == 32
    assert refresh_digest(t1) == refresh_digest(t1)
    assert refresh_digest(t1) != refresh_digest(t2)
