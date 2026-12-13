import secrets
from uuid import uuid4

import pytest
from fastapi import HTTPException, Request

from app.core.http.wire import PageRequest
from app.core.idempotency.guard import digest
from app.core.security.context import Actor, authorize, visible


def test_no_client_identity() -> None:
    request = Request({"type": "http", "headers": [(b"x-actor", str(uuid4()).encode())]})
    with pytest.raises(HTTPException) as missing:
        authorize(request)
    assert missing.value.status_code == 401
    actor = Actor(uuid4())
    request.scope["verified_actor"] = actor
    assert authorize(request) == actor
    with pytest.raises(HTTPException) as hidden:
        visible(False)
    assert hidden.value.status_code == 404


def test_digest() -> None:
    secret = secrets.token_bytes(32)
    payload = PageRequest(cursor="private-canary")
    value = digest(payload, secret)
    assert value == digest(payload, secret) and b"private-canary" not in value
    assert value != digest(PageRequest(), secret)
    with pytest.raises(ValueError):
        digest(payload, b"")
