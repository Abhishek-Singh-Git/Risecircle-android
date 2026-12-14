"""Google Auth OAuth2 JWT-bearer + Firebase Cloud Messaging HTTP v1 adapter."""

from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from typing import Any

import httpx
import jwt

from app.adapters.fcm.port import FcmHint, FcmSendResult, FcmStatus
from app.core.config import ConfigurationError

_OAUTH_TOKEN_URL = "https://oauth2.googleapis.com/token"  # noqa: S105
_FCM_SCOPE = "https://www.googleapis.com/auth/firebase.messaging"


@dataclass(slots=True)
class GoogleFcmHttpV1Adapter:
    project_id: str
    client_email: str
    private_key_pem: str
    token_url: str = _OAUTH_TOKEN_URL
    fcm_base_url: str = "https://fcm.googleapis.com/v1"
    timeout_seconds: float = 5.0
    _cached_token: str | None = field(default=None, init=False, repr=False)
    _cached_exp: float = field(default=0.0, init=False, repr=False)

    @classmethod
    def from_service_account_json(cls, raw_json: str) -> GoogleFcmHttpV1Adapter:
        try:
            data: dict[str, Any] = json.loads(raw_json)
        except json.JSONDecodeError as exc:
            raise ConfigurationError("FCM_SERVICE_ACCOUNT_JSON must be valid JSON") from exc
        project_id = str(data.get("project_id", "")).strip()
        client_email = str(data.get("client_email", "")).strip()
        private_key = str(data.get("private_key", "")).strip()
        if not project_id or not client_email or not private_key:
            raise ConfigurationError(
                "FCM_SERVICE_ACCOUNT_JSON missing project_id, client_email, or private_key"
            )
        return cls(
            project_id=project_id,
            client_email=client_email,
            private_key_pem=private_key,
        )

    def _build_assertion(self, now: int) -> str:
        claims = {
            "iss": self.client_email,
            "scope": _FCM_SCOPE,
            "aud": self.token_url,
            "iat": now,
            "exp": now + 3600,
        }
        return str(jwt.encode(claims, self.private_key_pem, algorithm="RS256"))

    async def _access_token(self, client: httpx.AsyncClient) -> str:
        now = time.time()
        if self._cached_token and now < (self._cached_exp - 60):
            return self._cached_token
        assertion = self._build_assertion(int(now))
        resp = await client.post(
            self.token_url,
            data={
                "grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer",
                "assertion": assertion,
            },
        )
        resp.raise_for_status()
        body = resp.json()
        token = str(body["access_token"])
        expires_in = int(body.get("expires_in", 3600))
        self._cached_token = token
        self._cached_exp = now + expires_in
        return token

    async def send_hint(
        self,
        *,
        token: str,
        hint: FcmHint,
        ttl_seconds: int,
    ) -> FcmSendResult:
        bounded_ttl = max(1, min(ttl_seconds, 86400))
        payload = {
            "message": {
                "token": token,
                "data": {
                    "event_id": hint.event_id,
                    "category": hint.category,
                },
                "android": {
                    "priority": "normal",
                    "ttl": f"{bounded_ttl}s",
                },
            }
        }
        url = f"{self.fcm_base_url}/projects/{self.project_id}/messages:send"
        async with httpx.AsyncClient(timeout=self.timeout_seconds) as client:
            try:
                bearer = await self._access_token(client)
                resp = await client.post(
                    url,
                    json=payload,
                    headers={"Authorization": f"Bearer {bearer}"},
                )
            except httpx.HTTPError:
                return FcmSendResult(status=FcmStatus.TRANSIENT_ERROR, error_code="TRANSPORT")

        if 200 <= resp.status_code < 300:
            return FcmSendResult(status=FcmStatus.SENT)
        if resp.status_code == 404:
            return FcmSendResult(status=FcmStatus.UNREGISTERED, error_code="UNREGISTERED")
        if resp.status_code in {429, 500, 502, 503, 504}:
            return FcmSendResult(
                status=FcmStatus.TRANSIENT_ERROR, error_code=f"HTTP_{resp.status_code}"
            )
        return FcmSendResult(
            status=FcmStatus.PERMANENT_ERROR, error_code=f"HTTP_{resp.status_code}"
        )
