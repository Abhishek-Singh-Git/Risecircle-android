"""Configuration for isolated workforce administration."""

from __future__ import annotations

import ipaddress
import os
import re
from collections.abc import Mapping
from dataclasses import dataclass, field

from app.core.config import ConfigurationError, Environment, load_settings

type IpNetwork = ipaddress.IPv4Network | ipaddress.IPv6Network


@dataclass(frozen=True, slots=True)
class AdminSettings:
    environment: Environment
    oidc_issuer: str
    oidc_client_id: str
    oidc_client_secret: str = field(repr=False)
    oidc_redirect_uri: str
    oidc_audience: str
    oidc_auth_endpoint: str
    oidc_token_endpoint: str
    oidc_jwks_uri: str
    trusted_proxies: tuple[IpNetwork, ...]
    session_hmac_key: bytes = field(repr=False)
    cookie_secure: bool


def _parse_proxies(raw: str) -> tuple[IpNetwork, ...]:
    items = [item.strip() for item in raw.split(",") if item.strip()]
    if not items:
        raise ConfigurationError("ADMIN_TRUSTED_PROXIES requires at least one CIDR or IP")
    networks: list[IpNetwork] = []
    for item in items:
        try:
            networks.append(ipaddress.ip_network(item, strict=False))
        except ValueError:
            raise ConfigurationError("ADMIN_TRUSTED_PROXIES contains an invalid CIDR") from None
    return tuple(networks)


def load_admin_settings(source: Mapping[str, str] | None = None) -> AdminSettings:
    values = os.environ if source is None else source
    env = load_settings(values).environment
    issuer = values.get("ADMIN_OIDC_ISSUER", "").strip()
    client_id = values.get("ADMIN_OIDC_CLIENT_ID", "").strip()
    client_secret = values.get("ADMIN_OIDC_CLIENT_SECRET", "").strip()
    redirect_uri = values.get("ADMIN_OIDC_REDIRECT_URI", "").strip()
    audience = values.get("ADMIN_OIDC_AUDIENCE", "risecircle-admin").strip()
    auth_endpoint = values.get("ADMIN_OIDC_AUTH_ENDPOINT", "").strip()
    token_endpoint = values.get("ADMIN_OIDC_TOKEN_ENDPOINT", "").strip()
    jwks_uri = values.get("ADMIN_OIDC_JWKS_URI", "").strip()
    proxies_raw = values.get("ADMIN_TRUSTED_PROXIES", "127.0.0.1/32")
    hmac_hex = values.get("ADMIN_SESSION_HMAC_KEY", "").strip()
    cookie_secure_raw = values.get("ADMIN_COOKIE_SECURE", "true").strip().lower()

    if not all(
        (
            issuer,
            client_id,
            client_secret,
            redirect_uri,
            audience,
            auth_endpoint,
            token_endpoint,
            jwks_uri,
        )
    ):
        raise ConfigurationError("ADMIN_OIDC_* settings are required")
    if audience == "risecircle-api":
        raise ConfigurationError("ADMIN_OIDC_AUDIENCE must be distinct from consumer API")
    if not re.fullmatch(r"[0-9a-fA-F]{64}", hmac_hex):
        raise ConfigurationError("ADMIN_SESSION_HMAC_KEY must be 32-byte hex")
    if cookie_secure_raw not in {"true", "false"}:
        raise ConfigurationError("ADMIN_COOKIE_SECURE must be true or false")
    cookie_secure = cookie_secure_raw == "true"

    if env in (Environment.STAGE, Environment.PROD):
        if not cookie_secure:
            raise ConfigurationError("ADMIN_COOKIE_SECURE must be true in stage/prod")
        for url in (issuer, redirect_uri, auth_endpoint, token_endpoint, jwks_uri):
            if not url.startswith("https://"):
                raise ConfigurationError("ADMIN_OIDC_* URLs must use https in stage/prod")

    return AdminSettings(
        environment=env,
        oidc_issuer=issuer,
        oidc_client_id=client_id,
        oidc_client_secret=client_secret,
        oidc_redirect_uri=redirect_uri,
        oidc_audience=audience,
        oidc_auth_endpoint=auth_endpoint,
        oidc_token_endpoint=token_endpoint,
        oidc_jwks_uri=jwks_uri,
        trusted_proxies=_parse_proxies(proxies_raw),
        session_hmac_key=bytes.fromhex(hmac_hex),
        cookie_secure=cookie_secure,
    )
