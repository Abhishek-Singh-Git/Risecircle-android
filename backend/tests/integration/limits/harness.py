"""Private probes using the real public app factory and a trusted test actor."""

import asyncio
import secrets
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from uuid import UUID

import pytest
from fastapi import Request
from httpx import ASGITransport, AsyncClient, Response
from redis.exceptions import RedisError
from sqlalchemy import text
from starlette.types import Receive, Scope, Send
from testcontainers.core.container import DockerContainer

from app.core.http.boundary import PUBLIC
from app.core.http.wire import envelope
from app.core.limits.service import Action, Admission, Withdrawal
from app.core.security.context import Actor, authorize, scoped, visible
from app.main import create_app

IMAGE = "redis:7.4.12-bookworm"


def configure(mp: pytest.MonkeyPatch) -> None:
    mp.setenv("APP_ENV", "test")
    mp.setenv("SAFETY_LIMIT_PER_MINUTE", "2")
    mp.setenv("LIMIT_HMAC_KEY", secrets.token_hex(32))
    mp.setenv("REDIS_HOST", "127.0.0.1")
    mp.setenv("REDIS_PASSWORD", secrets.token_hex(32))
    mp.delenv("TRUSTED_PROXY_CIDRS", raising=False)
    mp.setitem(PUBLIC, ("POST", "/v1/write"), Action("probe"))
    mp.setitem(PUBLIC, ("POST", "/v1/other"), Action("other"))
    for action in Withdrawal:
        mp.setitem(PUBLIC, ("POST", "/v1/" + action.value), action)


@asynccontextmanager
async def server(mp: pytest.MonkeyPatch) -> AsyncIterator[DockerContainer]:
    import os

    box = DockerContainer(IMAGE).with_exposed_ports(6379)
    box.with_command(
        [
            "redis-server",
            "--requirepass",
            os.environ["REDIS_PASSWORD"],
            "--save",
            "",
            "--appendonly",
            "no",
        ]
    )
    with box:
        mp.setenv("REDIS_PORT", str(box.get_exposed_port(6379)))
        async with replica(None) as (_, admission):
            async with asyncio.timeout(20):
                while True:
                    try:
                        info = await admission.client.info("server")
                        assert info["redis_version"] == "7.4.12"
                        break
                    except (RedisError, OSError):
                        await asyncio.sleep(0.15)
        yield box


@asynccontextmanager
async def replica(
    actor: Actor | None, owner: Actor | None = None
) -> AsyncIterator[tuple[AsyncClient, Admission]]:
    app = create_app()

    async def write() -> None:
        return None

    async def withdraw(request: Request) -> None:
        principal = authorize(request)
        visible(principal == owner)
        async with scoped(
            app.state.database, principal, "probe.withdraw", principal.subject
        ) as session:
            await session.execute(
                text("UPDATE public.withdraw_test SET active=false WHERE subject=:id"),
                {"id": principal.subject},
            )

    for method, path in PUBLIC:
        app.add_api_route(
            path,
            withdraw if path.startswith("/v1/safety.") else write,
            methods=[method],
            include_in_schema=False,
            status_code=200,
        )

    async def trusted(scope: Scope, receive: Receive, send: Send) -> None:
        if actor:
            scope["verified_actor"] = actor
        await app(scope, receive, send)

    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=ASGITransport(app=trusted), base_url="http://localhost") as http,
    ):
        yield http, app.state.admission


def denial(response: Response, status: int) -> int:
    assert response.status_code == status
    assert response.json() == envelope(status, UUID(response.headers["x-request-id"])).model_dump(
        mode="json"
    )
    if status != 429:
        assert "retry-after" not in response.headers
        return 0
    delay = response.headers["retry-after"]
    assert delay.isdigit() and 1 <= int(delay) <= 60
    return int(delay)
