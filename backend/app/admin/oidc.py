"""Server-side OIDC Authorization Code + PKCE + MFA assurance client using Authlib & joserfc."""

from __future__ import annotations

import asyncio
import base64
import hashlib
import secrets
from dataclasses import dataclass

import httpx
from authlib.common.urls import add_params_to_uri
from joserfc import jwt as jose_jwt
from joserfc.errors import JoseError
from joserfc.jwk import KeySet

from app.admin.config import AdminSettings

_MFA_AMR_VALUES = frozenset({"mfa", "otp", "hwk", "swk", "fido", "webauthn"})


class OidcUnavailableError(RuntimeError):
    """Raised when the upstream IdP cannot be reached or times out."""


class OidcVerificationError(ValueError):
    """Raised when OIDC tokens, claims, nonce, or MFA assurance fail validation."""


@dataclass(frozen=True, slots=True)
class VerifiedAdminClaims:
    issuer: str
    sub: str
    amr_mfa: bool


def generate_pkce_pair() -> tuple[str, str]:
    verifier = secrets.token_urlsafe(48)
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    challenge = base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")
    return verifier, challenge


def build_authorization_url(
    settings: AdminSettings,
    *,
    state: str,
    nonce: str,
    code_challenge: str,
) -> str:
    return str(
        add_params_to_uri(
            settings.oidc_auth_endpoint,
            [
                ("response_type", "code"),
                ("client_id", settings.oidc_client_id),
                ("redirect_uri", settings.oidc_redirect_uri),
                ("scope", "openid profile email"),
                ("state", state),
                ("nonce", nonce),
                ("code_challenge", code_challenge),
                ("code_challenge_method", "S256"),
            ],
        )
    )


async def exchange_and_verify_id_token(
    settings: AdminSettings,
    *,
    code: str,
    code_verifier: str,
    expected_nonce: str,
    transport: httpx.AsyncBaseTransport | None = None,
) -> VerifiedAdminClaims:
    try:
        async with asyncio.timeout(5), httpx.AsyncClient(transport=transport, timeout=5.0) as http:
            token_resp = await http.post(
                settings.oidc_token_endpoint,
                data={
                    "grant_type": "authorization_code",
                    "code": code,
                    "redirect_uri": settings.oidc_redirect_uri,
                    "client_id": settings.oidc_client_id,
                    "client_secret": settings.oidc_client_secret,
                    "code_verifier": code_verifier,
                },
            )
            if token_resp.status_code >= 500:
                raise OidcUnavailableError("oidc_idp_unavailable")
            if token_resp.status_code >= 400:
                raise OidcVerificationError("oidc_exchange_failed")
            token_data = token_resp.json()

            jwks_resp = await http.get(settings.oidc_jwks_uri)
            if jwks_resp.status_code >= 500:
                raise OidcUnavailableError("oidc_idp_unavailable")
            jwks_resp.raise_for_status()
            jwks = jwks_resp.json()
    except (OidcUnavailableError, OidcVerificationError):
        raise
    except (httpx.HTTPError, TimeoutError, OSError) as exc:
        raise OidcUnavailableError("oidc_idp_unavailable") from exc

    raw_id_token = token_data.get("id_token")
    if not isinstance(raw_id_token, str) or not raw_id_token:
        raise OidcVerificationError("missing_id_token")

    try:
        key_set = KeySet.import_key_set(jwks)
        token = jose_jwt.decode(raw_id_token, key_set, algorithms=["RS256"])
        claims_requests = jose_jwt.JWTClaimsRegistry(
            leeway=30,
            iss={"essential": True, "value": settings.oidc_issuer},
            aud={"essential": True, "value": settings.oidc_audience},
            sub={"essential": True},
            nonce={"essential": True, "value": expected_nonce},
        )
        claims_requests.validate(token.claims)
    except (JoseError, ValueError) as exc:
        raise OidcVerificationError("invalid_id_token") from exc

    amr = token.claims.get("amr")
    amr_set = {str(item).lower() for item in amr} if isinstance(amr, list) else set()
    if not (amr_set & _MFA_AMR_VALUES):
        raise OidcVerificationError("mfa_required")

    return VerifiedAdminClaims(
        issuer=str(token.claims["iss"]),
        sub=str(token.claims["sub"]),
        amr_mfa=True,
    )
