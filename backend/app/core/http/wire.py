"""Shared v1 wire types and authenticated keyset pagination."""

import base64
import binascii
import hmac
import json
import re
from datetime import UTC, datetime, timedelta
from typing import Annotated, Literal
from uuid import UUID

from pydantic import AfterValidator, AwareDatetime, BaseModel, ConfigDict, Field


def utc(value: datetime) -> datetime:
    return value.astimezone(UTC)


Instant = Annotated[AwareDatetime, AfterValidator(utc)]
Version = Annotated[int, Field(ge=1, le=2**63 - 1)]
Limit = Annotated[int, Field(ge=1, le=50)]
Cursor = Annotated[str, Field(min_length=1, max_length=512, pattern=r"^[A-Za-z0-9_-]+$")]


class DTO(BaseModel):
    model_config = ConfigDict(
        strict=True, extra="forbid", allow_inf_nan=False, str_max_length=512, frozen=True
    )


class Resource(DTO):
    id: UUID
    version: Version


class PageRequest(DTO):
    limit: Limit = 20
    cursor: Cursor | None = None


class Page[T](DTO):
    items: list[T] = Field(max_length=50)
    next_cursor: Cursor | None
    server_time: Instant


class Health(DTO):
    status: Literal["ok", "unavailable"]


class Error(DTO):
    code: str
    message: str
    request_id: UUID
    fields: list[str] = Field(max_length=50)


class Envelope(DTO):
    error: Error


ERRORS = {
    400: ("bad_request", "Invalid request."),
    401: ("unauthorized", "Authentication required."),
    403: ("forbidden", "Access denied."),
    404: ("not_found", "Resource not found."),
    405: ("method_not_allowed", "Method not allowed."),
    409: ("conflict", "Resource conflict."),
    410: ("gone", "Resource expired."),
    413: ("too_large", "Request too large."),
    415: ("unsupported_media_type", "Expected JSON."),
    422: ("validation_error", "Invalid input."),
    429: ("rate_limited", "Too many requests."),
    500: ("internal_error", "Internal server error."),
    503: ("unavailable", "Service unavailable."),
}


def envelope(status: int, request_id: UUID) -> Envelope:
    code, message = ERRORS[status]
    return Envelope(error=Error(code=code, message=message, request_id=request_id, fields=[]))


class Position(DTO):
    time: Instant
    id: UUID


class _Token(DTO):
    position: Position
    expires_at: Instant


def _encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


class Cursors:
    """Bind the signed position to trusted actor and canonical route/filter context."""

    def __init__(self, key: bytes) -> None:
        if len(key) < 32:
            raise ValueError("cursor signing key required")
        self._key = hmac.digest(key, b"risecircle/v1/cursor", "sha256")

    def _mac(self, data: bytes, actor: UUID, filters: dict[str, str]) -> bytes:
        context = json.dumps(filters, sort_keys=True, separators=(",", ":")).encode()
        return hmac.digest(self._key, actor.bytes + context + b"\x00" + data, "sha256")

    def issue(self, position: Position, actor: UUID, filters: dict[str, str], now: datetime) -> str:
        body = _Token(position=position, expires_at=now + timedelta(minutes=15))
        data = body.model_dump_json().encode()
        return _encode(self._mac(data, actor, filters) + data)

    def read(self, token: str, actor: UUID, filters: dict[str, str], now: datetime) -> Position:
        if re.fullmatch(r"[A-Za-z0-9_-]{44,512}", token):
            try:
                raw = base64.urlsafe_b64decode(token + "=" * (-len(token) % 4))
            except binascii.Error:
                raise ValueError("invalid cursor") from None
            mac, data = raw[:32], raw[32:]
            if _encode(raw) == token and hmac.compare_digest(mac, self._mac(data, actor, filters)):
                value = _Token.model_validate_json(data)
                if now.tzinfo is not None and now < value.expires_at:
                    return value.position
        raise ValueError("invalid cursor")
