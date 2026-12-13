"""Service-side admission. A successful check never grants object access."""

import asyncio
import hmac
import os
import re
from dataclasses import dataclass, field
from enum import StrEnum

from fastapi import HTTPException, Request
from redis.asyncio import Redis
from redis.exceptions import RedisError
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.adapters.redis.windows import consume
from app.core.config import ConfigurationError
from app.core.db.runtime import Database
from app.core.limits.ingress import Address, Proxies, ingress, proxies
from app.core.security.context import Actor, authenticated, scoped


class Withdrawal(StrEnum):
    REVOKE = "safety.revoke"
    EXIT = "safety.exit"
    DELETE = "safety.delete"


@dataclass(frozen=True, slots=True)
class Action:
    """Additional limits registered by the server, never parsed from a request."""

    name: str
    seconds: int = 60
    actor: int | None = None
    target: int | None = None
    ip: int | None = None

    def __post_init__(self) -> None:
        if not re.fullmatch("[a-z][a-z0-9_.]{0,63}", self.name) or self.name in Withdrawal:
            raise ValueError("invalid action")
        for value in (self.seconds, self.actor, self.target, self.ip):
            if value is not None and (type(value) is not int or not 1 <= value <= 86400):
                raise ValueError("invalid window")


@dataclass(frozen=True, slots=True, repr=False)
class Dimensions:
    actor: Actor | None
    ip: Address | None = None
    target: str | None = None


class RateLimited(HTTPException):
    def __init__(self, seconds: int):
        super().__init__(429, headers={"Retry-After": str(seconds)})
        self.seconds = seconds


@dataclass(slots=True)
class Admission:
    database: Database
    client: Redis = field(repr=False)
    _safety_capacity: int = field(init=False)
    _key: bytes = field(init=False, repr=False)
    _trusted: Proxies = field(init=False, repr=False)

    def __post_init__(self) -> None:
        key = os.getenv("LIMIT_HMAC_KEY", "")
        if (
            not re.fullmatch("[a-fA-F0-9]{64}", key)
            or re.fullmatch(r"(.+)\1+", key, re.I)
            or key.lower() == os.getenv("APP_SECRET", "").lower()
        ):
            raise ConfigurationError("invalid limit key")
        capacity = os.getenv("SAFETY_LIMIT_PER_MINUTE", "")
        if not re.fullmatch("[1-9][0-9]{0,4}", capacity) or int(capacity) > 32767:
            raise ConfigurationError("invalid SAFETY_LIMIT_PER_MINUTE")
        self._safety_capacity = int(capacity)
        self._key = bytes.fromhex(key)
        self._trusted = proxies(os.getenv("TRUSTED_PROXY_CIDRS", ""))

    def _hash(self, label: str, value: str) -> bytes:
        return hmac.digest(self._key, f"rise.limit.v1\0{label}\0{value}".encode(), "sha256")

    async def admit(
        self, request: Request, action: Action | Withdrawal, target: str | None = None
    ) -> None:
        principal = request.scope.get("verified_actor")
        actor = authenticated(principal) if principal is not None else None
        address = None if isinstance(action, Withdrawal) else ingress(request, self._trusted)
        await self.limit(action, Dimensions(actor, address, target))

    def buckets(self, action: Action, dims: Dimensions) -> dict[str, tuple[int, int]]:
        if dims.ip is None:
            raise HTTPException(400)
        ip = str(dims.ip)
        actor = str(authenticated(dims.actor).subject) if dims.actor is not None else None
        result: dict[str, tuple[int, int]] = {}

        def add(label: str, value: str, count: int, seconds: int) -> None:
            key = "rise:{admission}:v1:" + self._hash(label, value).hex()
            result[key] = (count, seconds)

        if actor:
            add("baseline.actor", actor, 120, 60)
        else:
            add("baseline.ip", ip, 60, 60)
        if action.actor:
            if not actor:
                raise HTTPException(401)
            add("op." + action.name + ".actor", actor, action.actor, action.seconds)
        if action.target:
            if not dims.target or len(dims.target) > 512:
                raise HTTPException(422)
            add("op." + action.name + ".target", dims.target, action.target, action.seconds)
        if action.ip:
            add("op." + action.name + ".ip", ip, action.ip, action.seconds)
        return result

    async def limit(self, action: Action | Withdrawal, dimensions: Dimensions) -> None:
        if isinstance(action, Withdrawal):
            actor = authenticated(dimensions.actor)
            digest = self._hash(action.value, str(actor.subject))
            try:
                async with (
                    asyncio.timeout(1.5),
                    scoped(self.database, actor, action.value, actor.subject) as session,
                ):
                    await session.execute(text("SET LOCAL lock_timeout='750ms'"))
                    delay = await session.scalar(
                        text(
                            "SELECT infra.take_safety(:subject,:bucket,CAST(:capacity AS integer))"
                        ),
                        {
                            "subject": actor.subject,
                            "bucket": digest,
                            "capacity": self._safety_capacity,
                        },
                    )
            except (SQLAlchemyError, OSError):
                raise HTTPException(503) from None
            if type(delay) is not int or not 0 <= delay <= 60:
                raise HTTPException(503)
        else:
            windows = self.buckets(action, dimensions)
            try:
                delay = await consume(self.client, windows)
            except (RedisError, OSError, ValueError):
                raise HTTPException(503) from None
        if delay:
            raise RateLimited(delay)


async def cleanup(db: Database) -> None:
    async with asyncio.timeout(1.5), db.transaction() as session:
        await session.execute(text("SELECT infra.expire_safety()"))
