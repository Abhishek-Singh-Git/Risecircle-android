import asyncio
import logging
import secrets
from dataclasses import dataclass
from typing import Literal
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db.runtime import Database
from app.core.outbox.events import Event
from app.core.security.context import Actor, scoped
from app.jobs.registry import Handler


@dataclass(frozen=True)
class Lease:
    job: UUID
    token: UUID
    handler: str
    tries: int
    event: Event


async def schedule(db: Database) -> int:
    async with db.transaction() as session:
        return int(await session.scalar(text("SELECT infra.schedule()")) or 0)


async def claim(db: Database) -> Lease | None:
    async with db.transaction() as session:
        row = (await session.execute(text("SELECT * FROM infra.claim()"))).mappings().first()
        if row is None:
            return None
        return Lease(
            row["job"],
            row["lease"],
            row["handler"],
            row["tries"],
            Event.model_validate({k: row[k] for k in Event.model_fields}),
        )


def jitter(attempt: int) -> int:
    return 1 + secrets.randbelow(min(300, 2 ** (attempt + 2)))


async def settle(
    session: AsyncSession, item: Lease, action: Literal["heartbeat", "finish", "fail"]
) -> bool:
    return bool(
        await session.scalar(
            text("SELECT infra.settle(:job,:token,:action,CAST(:delay AS integer))"),
            {"job": item.job, "token": item.token, "action": action, "delay": jitter(item.tries)},
        )
    )


async def manage(
    db: Database, operator: Actor, scope: UUID, job: UUID, action: Literal["redrive", "revoke"]
) -> bool:
    async with scoped(db, operator, "jobs." + action, scope) as session:
        return bool(
            await session.scalar(
                text("SELECT infra.manage(:job,:action)"), {"job": job, "action": action}
            )
        )


class LostLease(Exception):
    pass


async def finish(db: Database, item: Lease, handler: Handler) -> None:
    async with asyncio.timeout(10), db.transaction() as session:
        if not await settle(session, item, "heartbeat"):
            raise LostLease
        await handler.effect(session, item.event)
        if not await settle(session, item, "finish"):
            raise LostLease


async def _external(db: Database, item: Lease, handler: Handler) -> None:
    if handler.deliver is None:
        return
    async with asyncio.timeout(90), asyncio.TaskGroup() as group:
        delivery = group.create_task(handler.deliver(item.event))
        while not delivery.done():
            done, _ = await asyncio.wait({delivery}, timeout=8)
            if not done:
                async with db.transaction() as session:
                    if not await settle(session, item, "heartbeat"):
                        raise LostLease
        if delivery.cancelled():
            raise LostLease


async def dispatch(db: Database, item: Lease, handlers: dict[str, Handler]) -> None:
    try:
        handler = handlers[item.handler]
        await _external(db, item, handler)
        await finish(db, item, handler)
    except Exception:
        logging.warning("Delivery unresolved job=%s attempt=%d", item.job, item.tries)
        async with db.transaction() as session:
            await settle(session, item, "fail")
