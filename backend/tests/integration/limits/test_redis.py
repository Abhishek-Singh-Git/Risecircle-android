import asyncio
import math
import secrets
from ipaddress import ip_address
from uuid import uuid4

import pytest
from httpx import AsyncClient

from app.core.limits.service import Action, Admission, Dimensions, RateLimited
from app.core.security.context import Actor
from tests.integration.limits.harness import configure, denial, replica, server


@pytest.mark.asyncio
async def test_shared_windows(monkeypatch: pytest.MonkeyPatch) -> None:
    configure(monkeypatch)
    # No database operations are permitted in this suite. Safety uses the PostgreSQL suite.
    monkeypatch.setenv("DB_PORT", "1")
    monkeypatch.setenv("DB_API_PASSWORD", secrets.token_hex(32))
    actor = Actor(uuid4())
    async with server(monkeypatch) as box, replica(actor) as (a, first):
        async with replica(actor) as (b, second):
            assert first.client.connection_pool is not second.client.connection_pool
            await saturate(a, b, 120)
            before = denial(await b.post("/v1/write"), 429)
        async with replica(actor) as (restarted, third):
            after = denial(await restarted.post("/v1/other"), 429)
            assert after <= before
            keys = await third.client.keys("rise:*")
            assert len(keys) == 1 and str(actor.subject).encode() not in keys[0]
            ttl = await third.client.pttl(keys[0])
            assert 0 < ttl <= 60000 and math.ceil(ttl / 1000) <= after <= math.ceil(ttl / 1000) + 1

        async with replica(None) as (anon, _), replica(None) as (peer, _):
            await saturate(anon, peer, 60)
            denial(await peer.post("/v1/write", headers={"x-forwarded-for": "198.51.100.9"}), 429)
        await reset_window(first)
        box.get_wrapped_container().stop(timeout=1)
        denial(await a.post("/v1/write"), 503)


async def saturate(a: AsyncClient, b: AsyncClient, cap: int) -> None:
    async def send(i: int) -> int:
        response = await (a if i % 2 else b).post(
            "/v1/write" if i % 3 else "/v1/other",
            headers={"x-forwarded-for": f"192.0.2.{i}", "x-actor": str(uuid4())},
        )
        return response.status_code

    statuses = []
    for start in range(0, cap + 12, 12):
        statuses.extend(await asyncio.gather(*(send(i) for i in range(start, start + 12))))
    assert statuses.count(200) == cap and statuses.count(429) == 12


async def reset_window(admission: Admission) -> None:
    dims = Dimensions(Actor(uuid4()), ip_address("192.0.2.4"), "private-canary")
    rule = Action("probe.window", seconds=2, actor=2, target=1, ip=3)
    keys = admission.buckets(rule, dims)
    await admission.limit(rule, dims)
    other = Dimensions(Actor(uuid4()), ip_address("192.0.2.7"), dims.target)
    with pytest.raises(RateLimited) as denied:
        await admission.limit(rule, other)
    assert 1 <= denied.value.seconds <= 2
    for key in admission.buckets(rule, other).keys() - keys.keys():
        assert await admission.client.get(key) is None
    key = next(k for k, v in keys.items() if v == (1, 2))
    # Cross a real Redis expiry, checking the last fractional second rounds up.
    async with asyncio.timeout(4):
        while await admission.client.pttl(key) > 900:
            await asyncio.sleep(0.03)
        with pytest.raises(RateLimited) as partial:
            await admission.limit(rule, dims)
        assert partial.value.seconds == 1
        while await admission.client.exists(key):
            await asyncio.sleep(0.03)
    await admission.limit(rule, dims)
    assert await admission.client.get(key) == b"1"
