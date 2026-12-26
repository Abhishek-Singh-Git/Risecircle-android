import asyncio
import json
import logging
import socket
import traceback
from collections.abc import AsyncIterator
from contextlib import AsyncExitStack, asynccontextmanager
from uuid import UUID

import pytest
import uvicorn
from fastapi import Depends, FastAPI
from fastapi.exceptions import RequestValidationError
from httpx import ASGITransport, AsyncClient, Response
from starlette.exceptions import HTTPException

from app.core.config import ConfigurationError
from app.core.http.boundary import MAX_BYTES, Boundary, http_error, invalid, write_key
from app.core.http.contracts import ROOT
from app.core.http.wire import PageRequest, envelope
from app.main import Runtime, _application, create_app, create_internal_app

CANARY = "private-canary"
pytestmark = pytest.mark.asyncio


@pytest.fixture(autouse=True)
def environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.delenv("APP_SECRET", raising=False)
    monkeypatch.delenv("RISECIRCLE_HTTP_HOST", raising=False)


@asynccontextmanager
async def client(app: FastAPI) -> AsyncIterator[AsyncClient]:
    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=ASGITransport(app=app), base_url="http://localhost") as http,
    ):
        yield http


def diagnostic() -> FastAPI:
    app = FastAPI(openapi_url=None)
    app.add_middleware(
        Boundary,
        host="localhost",
        allowed=frozenset(
            {("POST", "/probe"), ("GET", "/boom"), ("GET", "/denied"), ("POST", "/write")}
        ),
    )
    app.add_exception_handler(RequestValidationError, invalid)
    app.add_exception_handler(HTTPException, http_error)

    @app.post("/probe", include_in_schema=False)
    async def probe(query: PageRequest) -> PageRequest:
        return query

    @app.get("/boom", include_in_schema=False)
    async def boom() -> None:
        raise RuntimeError(CANARY)

    @app.get("/denied", include_in_schema=False)
    async def denied() -> None:
        raise HTTPException(403, detail=CANARY)

    @app.post("/write", include_in_schema=False, dependencies=[Depends(write_key)])
    async def write() -> PageRequest:
        return PageRequest()

    return app


def check_error(response: Response, status: int) -> None:
    assert response.status_code == status
    request_id = UUID(response.headers["x-request-id"])
    assert request_id.version == 4
    assert response.json() == envelope(status, request_id).model_dump(mode="json")


async def test_health_lifespan_and_ingress() -> None:
    app = create_internal_app()
    assert app.openapi()["paths"] == {}
    async with client(app) as http:
        for path in ("/internal/live", "/internal/ready"):
            result = await http.get(path)
            assert result.status_code == 200 and result.json() == {"status": "ok"}
            check_error(await http.post(path), 404)
            check_error(await http.get(path + "/"), 404)
            check_error(await http.get(path, headers={"host": "evil.test"}), 400)
        check_error(await http.get("/v1/accounts"), 401)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://localhost") as raw:
        assert (await raw.get("/internal/ready")).status_code == 503


async def test_release_fails_closed(monkeypatch: pytest.MonkeyPatch) -> None:
    import secrets

    monkeypatch.setenv("APP_ENV", "prod")
    monkeypatch.setenv("DB_HOST", "db.invalid")
    monkeypatch.setenv("DB_API_PASSWORD", secrets.token_hex(32))
    monkeypatch.setenv("APP_SECRET", secrets.token_hex(32))
    monkeypatch.setenv("LIMIT_HMAC_KEY", secrets.token_hex(32))
    monkeypatch.setenv("OTP_HMAC_KEY", secrets.token_hex(32))
    monkeypatch.setenv("REFRESH_HMAC_KEY", secrets.token_hex(32))
    monkeypatch.setenv("SAFETY_LIMIT_PER_MINUTE", "2")
    monkeypatch.setenv("REDIS_HOST", "test.upstash.io")
    monkeypatch.setenv("REDIS_PASSWORD", secrets.token_hex(32))
    app = create_app()
    assert not app.debug

    @app.post("/v1/future", include_in_schema=False)
    async def future() -> None:
        pytest.fail("unauthorized handler executed")

    async with client(app) as http:
        for path in ("/internal/live", "/internal/ready", "/docs", "/redoc", "/openapi.json"):
            reply = await http.get(
                path,
                headers={
                    "x-forwarded-for": "127.0.0.1",
                    "x-internal": "true",
                    "origin": "https://evil.test",
                },
            )
            check_error(reply, 404)
            assert "access-control-allow-origin" not in reply.headers
        check_error(
            await http.post(
                "/v1/future", headers={"authorization": "Bearer " + CANARY, "idempotency-key": "x"}
            ),
            401,
        )
        check_error(await http.get("/v1"), 401)


async def test_host_validation(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("RISECIRCLE_HTTP_HOST", "*")
    with pytest.raises(ConfigurationError):
        create_app()
    monkeypatch.setenv("RISECIRCLE_HTTP_HOST", "health.local")
    async with client(create_internal_app()) as http:
        check_error(await http.get("/internal/live"), 400)
        assert (
            await http.get("/internal/live", headers={"host": "health.local:8100"})
        ).status_code == 200


async def test_sanitized_logs(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.INFO, logger="risecircle.http")
    async with client(diagnostic()) as http:
        ids = set()
        for path, status in (("/boom", 500), ("/denied", 403), ("/" + CANARY, 404)):
            response = await http.get(
                path + "?token=" + CANARY, headers={"x-request-id": CANARY, "authorization": CANARY}
            )
            check_error(response, status)
            ids.add(response.headers["x-request-id"])
        assert len(ids) == 3
    messages = [
        record.getMessage() for record in caplog.records if record.name == "risecircle.http"
    ]
    assert len(messages) == 3 and CANARY not in "".join(messages)
    for line, route, code in zip(
        messages, ("/boom", "/denied", None), (500, 403, 404), strict=True
    ):
        data = json.loads(line)
        assert data.keys() == {
            "request_id",
            "user_id",
            "circle_id",
            "route",
            "latency_ms",
            "status",
        }
        assert data["request_id"] in ids and data["status"] == code
        assert data["route"] == route and data["latency_ms"] >= 0
        assert data["user_id"] is data["circle_id"] is None


@pytest.mark.parametrize(("body", "status"), json.loads((ROOT / "malformed.json").read_bytes()))
async def test_invalid_body(body: str, status: int, caplog: pytest.LogCaptureFixture) -> None:
    async with client(diagnostic()) as http:
        check_error(
            await http.post("/probe", content=body, headers={"content-type": "application/json"}),
            status,
        )
    assert CANARY not in caplog.text


async def test_size_and_media() -> None:
    async def chunks() -> AsyncIterator[bytes]:
        yield b" " * MAX_BYTES
        yield b"x"

    async with client(diagnostic()) as http:
        assert (await http.post("/probe", json={})).json() == {"limit": 20, "cursor": None}
        check_error(await http.post("/probe", content=b"{}"), 415)
        check_error(await http.post("/probe", content=chunks()), 413)
        check_error(await http.post("/probe", content=b"x" * (MAX_BYTES + 1)), 413)
        check_error(
            await http.post(
                "/probe", content=b"\xff", headers={"content-type": "application/json"}
            ),
            400,
        )


async def test_readiness_failure_and_recovery() -> None:
    runtime = Runtime()
    cleaned = asyncio.Event()

    async def waiting() -> bool:
        try:
            await asyncio.Event().wait()
            return True
        finally:
            cleaned.set()

    async def failure() -> bool:
        raise RuntimeError(CANARY)

    runtime.probes.update(waiting=waiting, failure=failure)
    async with client(_application(internal=True, runtime=runtime)) as http:
        response = await http.get("/internal/ready")
        assert response.status_code == 503 and response.json() == {"status": "unavailable"}
        assert cleaned.is_set()
        assert (await http.get("/internal/live")).status_code == 200
        runtime.probes.clear()
        assert (await http.get("/internal/ready")).status_code == 200
    assert not runtime.running


@pytest.mark.parametrize("phase", ["startup", "shutdown"])
async def test_lifespan_failure(phase: str) -> None:
    runtime = Runtime()
    released = []

    async def stop() -> None:
        released.append(True)
        if phase == "shutdown":
            raise RuntimeError(CANARY)

    async def start(stack: AsyncExitStack) -> None:
        stack.push_async_callback(stop)
        if phase == "startup":
            raise RuntimeError(CANARY)

    runtime.startup.append(start)
    with pytest.raises(RuntimeError, match=phase) as error:
        async with client(_application(internal=True, runtime=runtime)):
            assert phase == "shutdown"
    assert not runtime.running and released == [True]
    assert CANARY not in "".join(traceback.format_exception(error.value))


async def test_cancellation() -> None:
    runtime = Runtime()
    entered = asyncio.Event()

    async def wait() -> bool:
        entered.set()
        await asyncio.Event().wait()
        return True

    runtime.probes["wait"] = wait
    async with client(_application(internal=True, runtime=runtime)) as http:
        task = asyncio.create_task(http.get("/internal/ready"))
        await asyncio.wait_for(entered.wait(), 2)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task


async def test_write_key() -> None:
    async with client(diagnostic()) as http:
        check_error(await http.post("/write"), 422)
        check_error(await http.post("/write", headers={"idempotency-key": "x" * 129}), 422)
        check_error(
            await http.post("/write", headers=[("idempotency-key", "a"), ("idempotency-key", "b")]),
            400,
        )
        check_error(await http.post("/write", headers={"idempotency-key": "abc-123"}), 422)
        assert (
            await http.post(
                "/write", headers={"idempotency-key": "d8dc825f-f888-4eed-ad70-32c33b149d2f"}
            )
        ).status_code == 200


@pytest.mark.parametrize("internal", [False, True])
async def test_loopback_ingress(internal: bool) -> None:
    app = create_internal_app() if internal else create_app()
    config = uvicorn.Config(
        app, access_log=False, proxy_headers=False, log_config=None, lifespan="on"
    )
    server = uvicorn.Server(config)
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        url = f"http://127.0.0.1:{listener.getsockname()[1]}"
        task = asyncio.create_task(server.serve(sockets=[listener]))
        try:
            async with asyncio.timeout(10):
                while not server.started:
                    if task.done():
                        await task
                        pytest.fail("server exited before startup")
                    await asyncio.sleep(0.02)
                async with AsyncClient(
                    base_url=url, headers={"host": "localhost"}, trust_env=False
                ) as http:
                    for path in ("/internal/live", "/internal/ready"):
                        result = await http.get(path)
                        if internal:
                            assert result.status_code == 200 and result.json() == {"status": "ok"}
                        else:
                            check_error(result, 404)
        finally:
            server.should_exit = True
            await asyncio.wait_for(task, 5)
