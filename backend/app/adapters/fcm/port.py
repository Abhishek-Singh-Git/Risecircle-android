"""Push delivery port, opaque hint DTO, and test/live adapter factory."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Protocol

from app.core.config import ConfigurationError, Environment, load_settings


class FcmStatus(StrEnum):
    SENT = "sent"
    UNREGISTERED = "unregistered"
    TRANSIENT_ERROR = "transient_error"
    PERMANENT_ERROR = "permanent_error"


@dataclass(frozen=True, slots=True)
class FcmHint:
    """Opaque data-only push hint; never carries raw content or PII."""

    event_id: str
    category: str


@dataclass(frozen=True, slots=True)
class FcmSendResult:
    status: FcmStatus
    error_code: str | None = None


class FcmTransientError(RuntimeError):
    """Raised on transient FCM delivery failures so the worker can retry."""


class FcmPort(Protocol):
    async def send_hint(
        self,
        *,
        token: str,
        hint: FcmHint,
        ttl_seconds: int,
    ) -> FcmSendResult: ...


@dataclass(slots=True)
class FakeFcmAdapter:
    """In-memory provider fake for local and automated tests."""

    sent: list[tuple[str, FcmHint, int]] = field(default_factory=list)
    unregistered_tokens: set[str] = field(default_factory=set)
    transient_tokens: set[str] = field(default_factory=set)
    permanent_tokens: set[str] = field(default_factory=set)

    async def send_hint(
        self,
        *,
        token: str,
        hint: FcmHint,
        ttl_seconds: int,
    ) -> FcmSendResult:
        if token in self.unregistered_tokens:
            return FcmSendResult(status=FcmStatus.UNREGISTERED, error_code="UNREGISTERED")
        if token in self.transient_tokens:
            return FcmSendResult(status=FcmStatus.TRANSIENT_ERROR, error_code="UNAVAILABLE")
        if token in self.permanent_tokens:
            return FcmSendResult(status=FcmStatus.PERMANENT_ERROR, error_code="INVALID_ARGUMENT")
        self.sent.append((token, hint, ttl_seconds))
        return FcmSendResult(status=FcmStatus.SENT)


_DEFAULT_FAKE_ADAPTER = FakeFcmAdapter()


def default_fake_fcm() -> FakeFcmAdapter:
    return _DEFAULT_FAKE_ADAPTER


def build_fcm_adapter() -> FcmPort:
    settings = load_settings()
    mode = os.getenv(
        "FCM_ADAPTER",
        "fake" if settings.environment in {Environment.LOCAL, Environment.TEST} else "http_v1",
    )
    if mode == "fake":
        if settings.environment not in {Environment.LOCAL, Environment.TEST}:
            raise ConfigurationError("Fake FCM adapter permitted only in local/test")
        return _DEFAULT_FAKE_ADAPTER
    if mode == "http_v1":
        from app.adapters.fcm.http_v1 import GoogleFcmHttpV1Adapter

        sa_json = os.getenv("FCM_SERVICE_ACCOUNT_JSON", "")
        if not sa_json:
            raise ConfigurationError("FCM_SERVICE_ACCOUNT_JSON required for http_v1 adapter")
        return GoogleFcmHttpV1Adapter.from_service_account_json(sa_json)
    raise ConfigurationError("invalid FCM_ADAPTER")
