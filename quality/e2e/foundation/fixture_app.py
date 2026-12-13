"""Test-only authenticated ASGI fixture for S09 foundation checkpoint.

Never imported by backend/app/. Refuses to construct outside APP_ENV=test.
"""

from __future__ import annotations

import asyncio
import base64
import binascii
import hmac
import json
import os
import re
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import AsyncExitStack, asynccontextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any
from uuid import UUID, uuid4

from fastapi import Depends, FastAPI, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import Field
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.exceptions import HTTPException
from starlette.types import Receive, Scope, Send

from app.adapters.redis.windows import connect
from app.core.config import ConfigurationError, Environment, load_settings
from app.core.db.runtime import Database
from app.core.http.boundary import Boundary, http_error, invalid, write_key
from app.core.http.contracts import attach_contract
from app.core.http.wire import DTO, Page, Resource, envelope
from app.core.idempotency.guard import mutate
from app.core.limits.service import Action, Admission, Withdrawal
from app.core.outbox.events import Event, enqueue
from app.core.security.context import Actor, authorize, scoped
from app.main import HttpSettings, Runtime

FOUNDATION_EVENT_KIND = "foundation.recorded"
FOUNDATION_HANDLER = "foundation.effect"
FOUNDATION_OPERATION = "foundation.item.create"

FOUNDATION_ROUTES: dict[tuple[str, str], Action | Withdrawal] = {
    ("GET", "/v1/foundation/items"): Action("foundation.read"),
    ("GET", "/v1/foundation/item"): Action("foundation.item"),
    ("GET", "/v1/foundation/old-page"): Action("foundation.old"),
    ("GET", "/v1/foundation/burst"): Action("foundation.burst", seconds=45, actor=2),
    ("POST", "/v1/foundation/items"): Action("foundation.write"),
    ("POST", "/v1/foundation/rollback"): Action("foundation.rollback"),
    ("POST", "/v1/foundation/safety-revoke"): Withdrawal.REVOKE,
}


class FoundationItemRequest(DTO):
    item: Annotated[str, Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9._ -]+$")]


class TokenAuthority:
    """Server-signed test token authority. Never trusts client-supplied actor headers."""

    def __init__(self, key: bytes) -> None:
        if len(key) < 32:
            raise ValueError("test token signing key requires at least 32 bytes")
        self._key = hmac.digest(key, b"risecircle/test/foundation-token", "sha256")

    def issue(self, actor: Actor, *, ttl_seconds: int = 900) -> str:
        exp = int((datetime.now(UTC) + timedelta(seconds=ttl_seconds)).timestamp())
        payload = json.dumps(
            {"sub": str(actor.subject), "exp": exp}, separators=(",", ":")
        ).encode()
        mac = hmac.digest(self._key, payload, "sha256")
        return base64.urlsafe_b64encode(mac + payload).rstrip(b"=").decode("ascii")

    def verify(self, header: str | None) -> Actor | None:
        if not header or not header.startswith("Bearer "):
            return None
        token = header[7:].strip()
        if not re.fullmatch(r"[A-Za-z0-9_-]{40,512}", token):
            return None
        try:
            raw = base64.urlsafe_b64decode(token + "=" * (-len(token) % 4))
        except binascii.Error:
            return None
        if len(raw) < 33:
            return None
        mac, payload = raw[:32], raw[32:]
        if not hmac.compare_digest(mac, hmac.digest(self._key, payload, "sha256")):
            return None
        try:
            claims = json.loads(payload.decode("utf-8"))
            if not isinstance(claims, dict):
                return None
            exp = claims.get("exp")
            sub = claims.get("sub")
            if type(exp) is not int or exp < int(datetime.now(UTC).timestamp()):
                return None
            if not isinstance(sub, str):
                return None
            parsed = UUID(sub)
            if str(parsed) != sub.lower():
                return None
            return Actor(parsed)
        except (ValueError, UnicodeDecodeError):
            return None


@dataclass(slots=True)
class DropHook:
    """Arms one post-commit TCP connection drop for simulating lost responses."""

    armed: bool = False
    drop_connection: Callable[[], Awaitable[None]] | None = None
    _lock: asyncio.Lock = field(default_factory=asyncio.Lock)

    async def trigger_if_armed(self) -> None:
        async with self._lock:
            if not self.armed:
                return
            self.armed = False
            hook = self.drop_connection
        if hook is not None:
            await hook()


def _error_responses() -> dict[int | str, dict[str, Any]]:
    return {
        status: {"$ref": f"#/components/responses/{code}"}
        for status, code in (
            (400, "bad_request"),
            (401, "unauthorized"),
            (403, "forbidden"),
            (404, "not_found"),
            (409, "conflict"),
            (413, "too_large"),
            (415, "unsupported_media_type"),
            (422, "validation_error"),
            (429, "rate_limited"),
            (500, "internal_error"),
            (503, "unavailable"),
        )
    }


def create_foundation_app(
    *,
    tokens: TokenAuthority,
    secret: bytes,
    drop_hook: DropHook | None = None,
    use_backends: bool = True,
) -> FastAPI:
    """Create the isolated test-only authenticated ASGI fixture application."""
    settings = load_settings()
    if settings.environment != Environment.TEST:
        raise RuntimeError("foundation fixture is permitted only in APP_ENV=test")
    if os.getenv("DB_MIGRATOR_PASSWORD") or os.getenv("POSTGRES_PASSWORD"):
        raise ConfigurationError("privileged database credentials in API")

    runtime = Runtime()
    host = HttpSettings().http_host
    if use_backends:

        async def install(stack: AsyncExitStack) -> None:
            database = Database()
            stack.push_async_callback(database.engine.dispose)
            runtime.probes["postgres"] = database.ready
            app.state.database = database
            client = connect(settings.environment)
            stack.push_async_callback(client.aclose)
            app.state.admission = Admission(database, client)

        runtime.startup.append(install)

    @asynccontextmanager
    async def lifespan(target: FastAPI) -> AsyncIterator[None]:
        async with runtime.lifespan(target):
            yield

    app = FastAPI(
        title="RiseCircle Foundation Fixture",
        version="1.0.0",
        lifespan=lifespan,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
        debug=False,
        redirect_slashes=False,
    )
    app.add_middleware(
        Boundary,
        host=host,
        allowed=frozenset(FOUNDATION_ROUTES),
        actions=FOUNDATION_ROUTES.copy(),
    )
    app.add_exception_handler(HTTPException, http_error)
    app.add_exception_handler(RequestValidationError, invalid)
    responses = _error_responses()

    @app.get("/v1/foundation/items", response_model=Page[Resource], responses=responses)
    async def list_items(
        request: Request,
        limit: Annotated[int, Query(ge=1, le=50)] = 20,
        cursor: Annotated[
            str | None, Query(min_length=1, max_length=512, pattern=r"^[A-Za-z0-9_-]+$")
        ] = None,
    ) -> Page[Resource]:
        del cursor
        principal = authorize(request)
        if not use_backends:
            return Page[Resource](items=[], next_cursor=None, server_time=datetime.now(UTC))
        async with scoped(app.state.database, principal, "foundation.read", principal.subject) as s:
            rows = (
                await s.execute(
                    text(
                        "SELECT id, version FROM public.foundation_records "
                        "ORDER BY created_at ASC, id ASC LIMIT :lim"
                    ),
                    {"lim": limit},
                )
            ).all()
        return Page[Resource](
            items=[Resource(id=row.id, version=row.version) for row in rows],
            next_cursor=None,
            server_time=datetime.now(UTC),
        )

    @app.get("/v1/foundation/item", response_model=Page[Resource], responses=responses)
    async def get_item(
        request: Request,
        cursor: Annotated[str, Query(min_length=1, max_length=512, pattern=r"^[A-Za-z0-9_-]+$")],
    ) -> Page[Resource]:
        principal = authorize(request)
        try:
            item_id = UUID(cursor)
        except ValueError:
            raise HTTPException(422) from None
        if str(item_id) != cursor.lower():
            raise HTTPException(422)
        if not use_backends:
            raise HTTPException(404)
        async with scoped(app.state.database, principal, "foundation.item", principal.subject) as s:
            row = (
                await s.execute(
                    text("SELECT id, version FROM public.foundation_records WHERE id = :id"),
                    {"id": item_id},
                )
            ).one_or_none()
        if row is None:
            raise HTTPException(404)
        return Page[Resource](
            items=[Resource(id=row.id, version=row.version)],
            next_cursor=None,
            server_time=datetime.now(UTC),
        )

    @app.get("/v1/foundation/old-page", response_model=Page[Resource], responses=responses)
    async def old_page(request: Request) -> Page[Resource]:
        authorize(request)
        return Page[Resource](
            items=[Resource(id=UUID("4c582031-672e-42fc-bf87-ec51f9bf2b0a"), version=1)],
            next_cursor=None,
            server_time=datetime(2026, 12, 13, tzinfo=UTC),
        )

    @app.get("/v1/foundation/burst", response_model=Page[Resource], responses=responses)
    async def burst(request: Request) -> Page[Resource]:
        authorize(request)
        return Page[Resource](items=[], next_cursor=None, server_time=datetime.now(UTC))

    @app.post(
        "/v1/foundation/items",
        status_code=201,
        response_model=Resource,
        responses=responses,
    )
    async def create_item(
        request: Request,
        payload: FoundationItemRequest,
        key: Annotated[UUID, Depends(write_key)],
    ) -> Resource:
        principal = authorize(request)
        if not use_backends:
            return Resource(id=key, version=1)

        async def policy(session: AsyncSession, existing: UUID | None) -> bool:
            del session, existing
            return True

        async def effect(session: AsyncSession) -> UUID:
            resource_id = uuid4()
            await session.execute(
                text("SELECT pg_advisory_xact_lock(hashtextextended(:s, 0))"),
                {"s": str(principal.subject)},
            )
            next_seq = int(
                await session.scalar(text("SELECT count(*) + 1 FROM public.foundation_records"))
                or 1
            )
            await session.execute(
                text(
                    "INSERT INTO public.foundation_records(id, actor_id, label, version) "
                    "VALUES (:id, :actor, :label, 1)"
                ),
                {"id": resource_id, "actor": principal.subject, "label": payload.item},
            )
            event = Event(
                event_id=uuid4(),
                stream=principal.subject,
                seq=next_seq,
                kind=FOUNDATION_EVENT_KIND,
                resource_id=resource_id,
                version=1,
                occurred_at=datetime.now(UTC),
            )
            await enqueue(session, event, (FOUNDATION_HANDLER,))
            return resource_id

        created_id = await mutate(
            app.state.database,
            principal,
            FOUNDATION_OPERATION,
            principal.subject,
            key,
            payload,
            secret,
            policy,
            effect,
        )
        if drop_hook is not None:
            await drop_hook.trigger_if_armed()
        return Resource(id=created_id, version=1)

    @app.post(
        "/v1/foundation/rollback",
        include_in_schema=False,
        response_model=Resource,
        responses=responses,
    )
    async def rollback_item(
        request: Request,
        payload: FoundationItemRequest,
        key: Annotated[UUID, Depends(write_key)],
    ) -> Resource:
        principal = authorize(request)
        del key
        if not use_backends:
            raise HTTPException(500)
        async with scoped(
            app.state.database, principal, "foundation.rollback", principal.subject
        ) as session:
            resource_id = uuid4()
            await session.execute(
                text("SELECT pg_advisory_xact_lock(hashtextextended(:s, 0))"),
                {"s": str(principal.subject)},
            )
            next_seq = int(
                await session.scalar(text("SELECT count(*) + 1 FROM public.foundation_records"))
                or 1
            )
            await session.execute(
                text(
                    "INSERT INTO public.foundation_records(id, actor_id, label, version) "
                    "VALUES (:id, :actor, :label, 1)"
                ),
                {"id": resource_id, "actor": principal.subject, "label": payload.item},
            )
            event = Event(
                event_id=uuid4(),
                stream=principal.subject,
                seq=next_seq,
                kind=FOUNDATION_EVENT_KIND,
                resource_id=resource_id,
                version=1,
                occurred_at=datetime.now(UTC),
            )
            await enqueue(session, event, (FOUNDATION_HANDLER,))
            raise RuntimeError("simulated post-enqueue rollback canary")

    @app.post("/v1/foundation/safety-revoke", response_model=Resource, responses=responses)
    async def safety_revoke(
        request: Request,
        payload: FoundationItemRequest,
        key: Annotated[UUID, Depends(write_key)],
    ) -> Resource:
        principal = authorize(request)
        if not use_backends:
            return Resource(id=key, version=1)

        async def policy(session: AsyncSession, existing: UUID | None) -> bool:
            del session, existing
            return True

        async def effect(session: AsyncSession) -> UUID:
            del session
            return key

        revoked_id = await mutate(
            app.state.database,
            principal,
            "foundation.safety",
            principal.subject,
            key,
            payload,
            secret,
            policy,
            effect,
        )
        return Resource(id=revoked_id, version=1)

    attach_contract(app)
    return app


def _bind_verified_actor(scope: Scope, tokens: TokenAuthority) -> None:
    if scope["type"] == "http":
        headers = {
            k.decode("latin1").lower(): v.decode("latin1") for k, v in scope.get("headers", [])
        }
        actor = tokens.verify(headers.get("authorization"))
        if actor is not None:
            scope["verified_actor"] = actor


def wrap_authenticated_asgi(
    app: FastAPI,
    tokens: TokenAuthority,
    *,
    preset_admission: Admission | None = None,
) -> Callable[[Scope, Receive, Send], Awaitable[None]]:
    """Test-only ASGI authentication boundary deriving verified_actor from signed tokens."""

    async def asgi(scope: Scope, receive: Receive, send: Send) -> None:
        _bind_verified_actor(scope, tokens)
        if scope["type"] == "http" and preset_admission is not None:
            app.state.admission = preset_admission
        await app(scope, receive, send)

    return asgi


class NoOpAdmission(Admission):
    """In-memory Admission subclass used strictly for isolated unit schema fuzzing."""

    def __init__(self) -> None:
        pass

    async def admit(
        self, request: Request, action: Action | Withdrawal, target: str | None = None
    ) -> None:
        del request, action, target


def build_schema_fuzz_asgi(tokens: TokenAuthority, secret: bytes) -> tuple[FastAPI, Any]:
    """Build an in-memory ASGI app without external DB/Redis for Schemathesis property checks."""
    app = create_foundation_app(tokens=tokens, secret=secret, use_backends=False)
    admission = NoOpAdmission()

    async def no_admission(scope: Scope, receive: Receive, send: Send) -> None:
        _bind_verified_actor(scope, tokens)
        if scope["type"] == "http" and not hasattr(app.state, "admission"):
            app.state.admission = admission
        await app(scope, receive, send)

    return app, no_admission


def json_envelope_error(status: int, request_id: UUID) -> JSONResponse:
    return JSONResponse(envelope(status, request_id).model_dump(mode="json"), status_code=status)
