"""Minimal local OIDC test IdP (ASGI) for isolated S16 workforce admin verification."""

from __future__ import annotations

import base64
import hashlib
import secrets
import time
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import parse_qs

import jwt
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import FastAPI, Request, Response
from fastapi.responses import JSONResponse


@dataclass
class IdpState:
    issuer: str
    client_id: str
    client_secret: str
    audience: str
    private_key: rsa.RSAPrivateKey = field(
        default_factory=lambda: rsa.generate_private_key(public_exponent=65537, key_size=2048)
    )
    kid: str = "idp-key-1"
    unavailable: bool = False
    codes: dict[str, dict[str, Any]] = field(default_factory=dict)

    def jwks(self) -> dict[str, Any]:
        pub = self.private_key.public_key()
        jwk = jwt.algorithms.RSAAlgorithm.to_jwk(pub, as_dict=True)
        jwk["kid"] = self.kid
        jwk["use"] = "sig"
        jwk["alg"] = "RS256"
        return {"keys": [jwk]}

    def issue_code(
        self,
        *,
        sub: str,
        nonce: str,
        code_challenge: str,
        amr: list[str] | None = None,
        aud: str | None = None,
        iss: str | None = None,
    ) -> str:
        code = secrets.token_urlsafe(24)
        self.codes[code] = {
            "sub": sub,
            "nonce": nonce,
            "code_challenge": code_challenge,
            "amr": ["pwd", "mfa"] if amr is None else amr,
            "aud": self.audience if aud is None else aud,
            "iss": self.issuer if iss is None else iss,
        }
        return code


def create_test_idp_app(state: IdpState) -> FastAPI:
    app = FastAPI(title="Local Test IdP", docs_url=None, redoc_url=None, openapi_url=None)

    @app.get("/.well-known/openid-configuration")
    async def discovery() -> JSONResponse:
        if state.unavailable:
            return JSONResponse({"error": "unavailable"}, status_code=503)
        return JSONResponse(
            {
                "issuer": state.issuer,
                "authorization_endpoint": f"{state.issuer}/authorize",
                "token_endpoint": f"{state.issuer}/token",
                "jwks_uri": f"{state.issuer}/jwks",
                "response_types_supported": ["code"],
                "code_challenge_methods_supported": ["S256"],
            }
        )

    @app.get("/jwks")
    async def jwks() -> Response:
        if state.unavailable:
            return JSONResponse({"error": "unavailable"}, status_code=503)
        return JSONResponse(state.jwks())

    @app.post("/token")
    async def token(request: Request) -> Response:
        if state.unavailable:
            return JSONResponse({"error": "unavailable"}, status_code=503)
        raw = (await request.body()).decode("utf-8")
        form = {k: v[0] for k, v in parse_qs(raw).items()}
        code = form.get("code", "")
        verifier = form.get("code_verifier", "")
        entry = state.codes.pop(code, None)
        if entry is None:
            return JSONResponse({"error": "invalid_grant"}, status_code=400)
        digest = hashlib.sha256(verifier.encode("ascii")).digest()
        challenge = base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")
        if challenge != entry["code_challenge"]:
            return JSONResponse({"error": "invalid_grant"}, status_code=400)

        now = int(time.time())
        id_token = jwt.encode(
            {
                "iss": entry["iss"],
                "aud": entry["aud"],
                "sub": entry["sub"],
                "nonce": entry["nonce"],
                "amr": entry["amr"],
                "iat": now,
                "nbf": now,
                "exp": now + 300,
            },
            state.private_key,
            algorithm="RS256",
            headers={"kid": state.kid},
        )
        return JSONResponse(
            {
                "access_token": secrets.token_urlsafe(24),
                "token_type": "Bearer",
                "expires_in": 300,
                "id_token": id_token,
            }
        )

    return app
