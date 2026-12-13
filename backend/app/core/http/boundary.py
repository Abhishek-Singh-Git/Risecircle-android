"""Fail-closed ASGI request boundary. Keep secrets and raw paths out of logs."""

import asyncio
import json
import logging
import math
import re
import time
from typing import Annotated, Never
from uuid import UUID, uuid4

from fastapi import Header, Request
from starlette.exceptions import HTTPException
from starlette.requests import ClientDisconnect
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.http.wire import ERRORS, Resource, envelope

LOG = logging.getLogger("risecircle.http")
LOG.setLevel(logging.INFO)
if not LOG.handlers:
    LOG.addHandler(logging.StreamHandler())
MAX_BYTES = 65536
PUBLIC: frozenset[tuple[str, str]] = frozenset()
HEALTH = frozenset({("GET", "/internal/live"), ("GET", "/internal/ready")})


def error(status: int, request_id: UUID) -> JSONResponse:
    code = status if status in ERRORS else 500
    return JSONResponse(envelope(code, request_id).model_dump(mode="json"), status_code=code)


async def http_error(request: Request, exc: Exception) -> JSONResponse:
    return error(
        exc.status_code if isinstance(exc, HTTPException) else 500, request.state.request_id
    )


async def invalid(request: Request, exc: Exception) -> JSONResponse:
    return error(422, request.state.request_id)


def _constant(_: str) -> Never:
    raise ValueError


def _float(value: str) -> float:
    number = float(value)
    if not math.isfinite(number):
        raise ValueError
    return number


def _object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError
    return result


async def _body(request: Request) -> bytes:
    lengths = request.headers.getlist("content-length")
    if lengths:
        if (
            len(lengths) != 1
            or not re.fullmatch("[0-9]{1,19}", lengths[0])
            or "transfer-encoding" in request.headers
        ):
            raise HTTPException(400)
        if int(lengths[0]) > MAX_BYTES:
            raise HTTPException(413)
    data = bytearray()
    async with asyncio.timeout(5):
        async for chunk in request.stream():
            if len(data) + len(chunk) > MAX_BYTES:
                raise HTTPException(413)
            data.extend(chunk)
    if lengths and int(lengths[0]) != len(data):
        raise HTTPException(400)
    if data:
        types = request.headers.getlist("content-type")
        if (
            len(types) != 1
            or types[0].partition(";")[0].strip().lower() != "application/json"
            or "content-encoding" in request.headers
        ):
            raise HTTPException(415)
        if request.method in {"GET", "HEAD"}:
            raise HTTPException(400)
        try:
            json.loads(
                data.decode("utf-8"),
                parse_constant=_constant,
                parse_float=_float,
                object_pairs_hook=_object,
            )
        except (ValueError, RecursionError):
            raise HTTPException(400) from None
    return bytes(data)


class Boundary:
    def __init__(self, app: ASGIApp, host: str, allowed: frozenset[tuple[str, str]]) -> None:
        self.app = app
        self.host = host
        self.allowed = allowed

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "websocket":
            await send({"type": "websocket.close", "code": 1008})
            return
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        start = time.monotonic()
        request = Request(scope, receive)
        request_id = uuid4()
        request.state.request_id = request_id
        status = 499
        started = False

        async def respond(message: Message) -> None:
            nonlocal status, started
            if message["type"] == "http.response.start":
                started = True
                status = message["status"]
                headers = [
                    (k, v) for k, v in message.get("headers", []) if k.lower() != b"x-request-id"
                ]
                message["headers"] = [*headers, (b"x-request-id", str(request_id).encode())]
            await send(message)

        try:
            hosts = request.headers.getlist("host")
            if len(hosts) != 1 or not re.fullmatch(
                re.escape(self.host) + r"(?::[0-9]{1,5})?", hosts[0].lower()
            ):
                raise HTTPException(400)
            path = scope["path"]
            if (request.method, path) not in self.allowed:
                raise HTTPException(401 if path == "/v1" or path.startswith("/v1/") else 404)
            data = await _body(request)
            delivered = False

            async def replay() -> Message:
                nonlocal delivered
                if delivered:
                    return await receive()
                delivered = True
                return {"type": "http.request", "body": data, "more_body": False}

            await self.app(scope, replay, respond)
        except ClientDisconnect:
            return
        except Exception as exc:
            if started:
                raise RuntimeError("response interrupted") from None
            code = exc.status_code if isinstance(exc, HTTPException) else 500
            if isinstance(exc, TimeoutError):
                code = 503
            await error(code, request_id)(scope, receive, respond)
        finally:
            LOG.info(
                json.dumps(
                    {
                        "request_id": str(request_id),
                        "user_id": None,
                        "circle_id": None,
                        "route": getattr(scope.get("route"), "path", None),
                        "latency_ms": round((time.monotonic() - start) * 1000, 3),
                        "status": status,
                    },
                    separators=(",", ":"),
                )
            )


def write_key(request: Request, idempotency_key: Annotated[str, Header(max_length=36)]) -> UUID:
    if len(request.headers.getlist("idempotency-key")) != 1:
        raise HTTPException(400)
    try:
        key = UUID(idempotency_key)
    except ValueError:
        raise HTTPException(422) from None
    if str(key) != idempotency_key.lower():
        raise HTTPException(422)
    return key


def require_current(expected: Resource, current: Resource) -> None:
    """Compare in the owning service transaction before a conditional write."""
    if expected.id != current.id or expected.version != current.version:
        raise HTTPException(409)
