import re
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from uuid import UUID

from fastapi import HTTPException, Request
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db.runtime import Database


@dataclass(frozen=True, slots=True)
class Actor:
    subject: UUID

    def __post_init__(self) -> None:
        if not isinstance(self.subject, UUID) or not self.subject.int:
            raise ValueError("invalid subject")


def authenticated(value: object) -> Actor:
    if not isinstance(value, Actor):
        raise HTTPException(401)
    return value


def authorize(request: Request) -> Actor:
    return authenticated(request.scope.get("verified_actor"))


def visible(allowed: bool) -> None:
    if allowed is not True:
        raise HTTPException(404)


@asynccontextmanager
async def scoped(
    db: Database, actor: Actor | None, operation: str, scope: UUID
) -> AsyncIterator[AsyncSession]:
    principal = authenticated(actor)
    if not re.fullmatch("[a-z][a-z0-9_.]{0,63}", operation) or not isinstance(scope, UUID):
        raise ValueError("invalid server context")
    async with db.transaction() as session:
        await session.execute(
            text("""
            SELECT set_config('rise.actor',:actor,true),
                   set_config('rise.operation',:operation,true),
                   set_config('rise.scope',:scope,true),
                   set_config('lock_timeout','3s',true)
        """),
            {"actor": str(principal.subject), "operation": operation, "scope": str(scope)},
        )
        yield session
