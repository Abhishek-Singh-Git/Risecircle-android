from typing import Literal
from uuid import UUID, uuid4

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession


async def stage(
    session: AsyncSession,
    outcome: Literal["applied", "replayed", "denied", "conflict"],
    resource: UUID | None = None,
) -> UUID:
    event = uuid4()
    await session.execute(
        text("""
      INSERT INTO infra.audit_events(id,actor_id,operation,scope,outcome,resource_id)
      VALUES (:id,current_setting('rise.actor')::uuid,current_setting('rise.operation'),
              current_setting('rise.scope')::uuid,:outcome,:resource)
    """),
        {"id": event, "outcome": outcome, "resource": resource},
    )
    return event
