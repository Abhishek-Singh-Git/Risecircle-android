import asyncio
import secrets
import socket
from ipaddress import ip_address
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import psycopg
import pytest
from fastapi import HTTPException, Request
from redis.asyncio.connection import SSLConnection
from sqlalchemy.exc import DBAPIError

from app.adapters.redis.windows import connect
from app.core.config import ConfigurationError, Environment
from app.core.db.runtime import Database, retry_delay
from app.core.http.boundary import failure
from app.core.limits.ingress import ingress, proxies
from app.core.limits.service import Action, Dimensions, RateLimited
from app.core.security.context import Actor
from tests.integration.limits.harness import configure, denial, replica


def peer(host: str, *xff: str) -> Request:
    return Request(
        {
            "type": "http",
            "client": (host, 123),
            "headers": [(b"x-forwarded-for", value.encode()) for value in xff],
        }
    )


def test_trusted_chain() -> None:
    trusted = proxies("10.0.0.0/8,2001:db8:1::/48")
    expected = ip_address("192.0.2.1")
    assert ingress(peer("::ffff:192.0.2.1", "203.0.113.2"), trusted) == expected
    assert ingress(peer("10.0.0.1", "203.0.113.2, 192.0.2.1, 2001:db8:1::a"), trusted) == expected
    for fields in ((), ("bad",), ("10.0.0.3",), ("192.0.2.1", "192.0.2.2"), ("fe80::1%a",)):
        with pytest.raises(HTTPException) as denied:
            ingress(peer("10.0.0.1", *fields), trusted)
        assert denied.value.status_code == 400
    for value in ("0.0.0.0/0", "::/0", "*", "10.0.0.0/8,"):
        with pytest.raises(ConfigurationError):
            proxies(value)


@pytest.mark.asyncio
async def test_retry_jitter() -> None:
    database = MagicMock(spec=Database)
    database.transaction.return_value.__aenter__.return_value = MagicMock()
    command = AsyncMock(
        side_effect=[
            DBAPIError(None, None, psycopg.errors.SerializationFailure()),
            DBAPIError(None, None, psycopg.errors.DeadlockDetected()),
            42,
        ]
    )
    with (
        patch("app.core.db.runtime.secrets.randbelow", side_effect=[7, 83, 0, 100]) as draw,
        patch("app.core.db.runtime.asyncio.sleep", new_callable=AsyncMock) as sleep,
    ):
        assert await Database.run(database, command, idempotent=True) == 42
        assert [item.args[0] for item in sleep.await_args_list] == [0.007, 0.083]
        assert retry_delay(0) == 0 and retry_delay(20) == 0.1
        assert [item.args[0] for item in draw.call_args_list] == [51, 101, 51, 101]
    assert command.await_count == 3


def test_error_headers() -> None:
    reply = failure(RateLimited(17), uuid4())
    assert reply.status_code == 429 and reply.headers["retry-after"] == "17"
    upload_limit = failure(HTTPException(429, headers={"Retry-After": "3600"}), uuid4())
    assert upload_limit.headers["retry-after"] == "3600"
    for invalid in ("0", "-1", "1.5", "1\r\nX-Private: secret"):
        reply = failure(HTTPException(429, headers={"Retry-After": invalid}), uuid4())
        assert "retry-after" not in reply.headers
    untrusted = failure(
        HTTPException(503, headers={"Retry-After": "1", "X-Private": "secret"}), uuid4()
    )
    assert "retry-after" not in untrusted.headers and "x-private" not in untrusted.headers


@pytest.mark.asyncio
async def test_tls_and_pool(monkeypatch: pytest.MonkeyPatch) -> None:
    configure(monkeypatch)
    for host in ("127.0.0.1", "wrong.upstash.io.invalid", "remote.test", "http://test.upstash.io"):
        monkeypatch.setenv("REDIS_HOST", host)
        with pytest.raises(ConfigurationError):
            connect(Environment.STAGE)
    monkeypatch.setenv("REDIS_HOST", "test.upstash.io")
    async with connect(Environment.PROD) as client:
        pool = client.connection_pool
        assert pool.max_connections == 16 and pool.connection_class is SSLConnection
        assert pool.connection_kwargs["ssl_cert_reqs"] == "required"
        assert pool.connection_kwargs["ssl_check_hostname"] is True
        assert pool.connection_kwargs["retry"].get_retries() == 0
    monkeypatch.delenv("REDIS_PASSWORD")
    with pytest.raises(ConfigurationError):
        connect(Environment.PROD)


@pytest.fixture
def prepared(monkeypatch: pytest.MonkeyPatch) -> None:
    configure(monkeypatch)
    monkeypatch.setenv("DB_PORT", "1")
    monkeypatch.setenv("DB_API_PASSWORD", secrets.token_hex(32))


@pytest.mark.asyncio
async def test_identity_and_redaction(prepared: None, monkeypatch: pytest.MonkeyPatch) -> None:
    actor = Actor(uuid4())
    address = ip_address("198.51.100.33")
    dims = Dimensions(actor, address, "private-canary")
    rule = Action("probe.send", actor=2, ip=3, target=4)
    async with replica(actor) as (_, admission):
        keys = admission.buckets(rule, dims)
        assert sorted(keys.values()) == [(2, 60), (3, 60), (4, 60), (120, 60)]
        baseline = admission.buckets(Action("other"), dims)
        assert len(baseline) == 1 and baseline.keys() <= keys.keys()
        assert list(admission.buckets(Action("anon"), Dimensions(None, address)).values()) == [
            (60, 60)
        ]
        for raw in (str(actor.subject), str(address), "private-canary"):
            assert raw not in repr(keys) + repr(admission) + repr(dims)
        with pytest.raises(HTTPException) as missing:
            admission.buckets(rule, Dimensions(None, address))
        assert missing.value.status_code == 401
        with pytest.raises(HTTPException) as target:
            admission.buckets(rule, Dimensions(actor, address))
        assert target.value.status_code == 422
    monkeypatch.setenv("LIMIT_HMAC_KEY", secrets.token_hex(32))
    async with replica(actor) as (_, another):
        assert another.buckets(rule, dims).keys().isdisjoint(keys.keys())
    for invalid in ("", "a" * 64, "short"):
        monkeypatch.setenv("LIMIT_HMAC_KEY", invalid)
        with pytest.raises(RuntimeError, match="service startup failed"):
            async with replica(actor):
                pytest.fail("unsafe startup")


@pytest.mark.asyncio
async def test_safety_configuration(prepared: None, monkeypatch: pytest.MonkeyPatch) -> None:
    for value in ("", "0", "-1", "1.5", "32768"):
        monkeypatch.setenv("SAFETY_LIMIT_PER_MINUTE", value)
        with pytest.raises(RuntimeError, match="service startup failed"):
            async with replica(None):
                pytest.fail("invalid safety limit accepted")
    monkeypatch.setenv("SAFETY_LIMIT_PER_MINUTE", "32767")
    async with replica(None) as (_, admission):
        assert admission._safety_capacity == 32767


@pytest.mark.asyncio
async def test_unavailable_is_not_quota(
    prepared: None, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    with socket.socket() as unused:
        unused.bind(("127.0.0.1", 0))
        monkeypatch.setenv("REDIS_PORT", str(unused.getsockname()[1]))
        async with replica(None) as (http, _):
            headers = {"x-actor": str(uuid4()), "x-forwarded-for": "private-canary"}
            denial(await http.post("/v1/write", headers=headers), 503)
            denial(await http.post("/v1/safety.exit", headers=headers), 401)
            denial(await http.post("/v1/unregistered"), 401)
            assert "private-canary" not in caplog.text and headers["x-actor"] not in caplog.text


@pytest.mark.asyncio
async def test_cancel_inflight(prepared: None, monkeypatch: pytest.MonkeyPatch) -> None:
    started = asyncio.Event()
    closed = asyncio.Event()

    async def hold(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        try:
            await reader.read(4096)
            started.set()
            await reader.read()
        finally:
            writer.close()
            closed.set()

    async with await asyncio.start_server(hold, "127.0.0.1", 0) as stalled:
        monkeypatch.setenv("REDIS_PORT", str(stalled.sockets[0].getsockname()[1]))
        async with replica(None) as (http, _):
            task = asyncio.create_task(http.post("/v1/write"))
            await asyncio.wait_for(started.wait(), 2)
            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await task
            await asyncio.wait_for(closed.wait(), 2)
