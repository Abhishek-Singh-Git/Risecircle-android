from __future__ import annotations

import json
from uuid import uuid4

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

from app.core.config import ConfigurationError
from app.core.security.jwt import JwtKeySet


def _generate_pem_pair() -> tuple[str, str]:
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    priv = key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    ).decode("utf-8")
    pub = (
        key.public_key()
        .public_bytes(
            serialization.Encoding.PEM,
            serialization.PublicFormat.SubjectPublicKeyInfo,
        )
        .decode("utf-8")
    )
    return priv, pub


def test_jwt_keyset_accepts_multiline_and_escaped_newline_pem(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    priv, pub = _generate_pem_pair()
    monkeypatch.setenv("APP_ENV", "stage")
    monkeypatch.setenv("JWT_ACTIVE_KID", "stage-test-1")

    sub = uuid4()
    sid = uuid4()

    # 1. Standard multiline PEM
    monkeypatch.setenv("JWT_PRIVATE_KEY", priv)
    monkeypatch.setenv("JWT_PUBLIC_KEYS", json.dumps({"stage-test-1": pub}))
    ks_multi = JwtKeySet.from_env()
    token, _ = ks_multi.issue_access(sub, sid)
    claims = ks_multi.verify_access(token)
    assert claims.subject == sub and claims.session_id == sid

    # 2. Single-line env var with literal \n (two characters)
    priv_escaped = priv.replace("\n", "\\n")
    pub_escaped = pub.replace("\n", "\\n")
    assert "\n" not in priv_escaped
    monkeypatch.setenv("JWT_PRIVATE_KEY", priv_escaped)
    monkeypatch.setenv("JWT_PUBLIC_KEYS", json.dumps({"stage-test-1": pub_escaped}))
    ks_escaped = JwtKeySet.from_env()
    token2, _ = ks_escaped.issue_access(sub, sid)
    claims2 = ks_escaped.verify_access(token2)
    assert claims2.subject == sub and claims2.session_id == sid
    # Cross-verify token from multiline keyset using escaped keyset
    assert ks_escaped.verify_access(token).subject == sub


def test_jwt_keyset_rejects_arbitrary_escapes(monkeypatch: pytest.MonkeyPatch) -> None:
    priv, pub = _generate_pem_pair()
    monkeypatch.setenv("APP_ENV", "stage")
    monkeypatch.setenv("JWT_ACTIVE_KID", "stage-test-1")
    monkeypatch.setenv("JWT_PRIVATE_KEY", priv.replace("\n", "\\r\\n"))
    monkeypatch.setenv("JWT_PUBLIC_KEYS", json.dumps({"stage-test-1": pub}))
    with pytest.raises(ConfigurationError):
        JwtKeySet.from_env()
