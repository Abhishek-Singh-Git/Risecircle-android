import hmac
import json
from collections.abc import Awaitable, Callable
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.audit.events import stage
from app.core.db.runtime import Database
from app.core.http.wire import DTO
from app.core.security.context import Actor, scoped

type Policy = Callable[[AsyncSession, UUID | None], Awaitable[bool]]
type Effect = Callable[[AsyncSession], Awaitable[UUID]]


def digest(payload: DTO, secret: bytes) -> bytes:
    if len(secret) < 32:
        raise ValueError("missing digest key")
    data = json.dumps(
        payload.model_dump(mode="json"), sort_keys=True, allow_nan=False, separators=(",", ":")
    ).encode()
    return hmac.digest(secret, b"rise.mutation.v1\0" + data, "sha256")


async def mutate(
    db: Database,
    actor: Actor,
    operation: str,
    scope: UUID,
    key: UUID,
    payload: DTO,
    secret: bytes,
    policy: Policy,
    effect: Effect,
) -> UUID:
    """Policy must lock/recheck live authority before returning and perform no writes."""
    if not isinstance(key, UUID):
        raise HTTPException(422)
    fingerprint = digest(payload, secret)
    async with scoped(db, actor, operation, scope) as session:
        identity = {"actor": actor.subject, "op": operation, "scope": scope, "key": key}
        # A subsequent READ COMMITTED statement sees the prior holder's commit.
        lock = f"{actor.subject}:{operation}:{scope}:{key}"
        await session.execute(
            text("SELECT pg_advisory_xact_lock(hashtextextended(:name,0))"), {"name": lock}
        )
        row = (
            await session.execute(
                text("""
            SELECT digest, resource_id FROM infra.mutation_keys
            WHERE actor_id=:actor AND operation=:op AND scope=:scope AND key=:key
        """),
                identity,
            )
        ).one_or_none()
        if await policy(session, None if row is None else row.resource_id) is not True:
            await stage(session, "denied")
            denial = 404
        elif row is not None and not hmac.compare_digest(row.digest, fingerprint):
            await stage(session, "conflict")
            denial = 409
        elif row is not None:
            reference: UUID = row.resource_id
            await stage(session, "replayed", reference)
            return reference
        else:
            resource = await effect(session)
            event = await stage(session, "applied", resource)
            await session.execute(
                text("""
        INSERT INTO infra.mutation_keys(actor_id,operation,scope,key,digest,resource_id,event_id)
              VALUES (:actor,:op,:scope,:key,:digest,:resource,:event)
            """),
                {**identity, "digest": fingerprint, "resource": resource, "event": event},
            )
            return resource
    raise HTTPException(denial)
