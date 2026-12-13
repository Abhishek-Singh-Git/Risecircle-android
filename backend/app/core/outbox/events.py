from datetime import datetime
from typing import Annotated
from uuid import UUID

from pydantic import Field
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.http.wire import DTO, Instant, Version


class Event(DTO):
    event_id: UUID
    stream: UUID
    seq: Version
    kind: Annotated[str, Field(pattern=r"^[a-z][a-z0-9_.]{0,63}$")]
    resource_id: UUID
    version: Version
    occurred_at: Instant


async def enqueue(
    session: AsyncSession,
    event: Event,
    handlers: tuple[str, ...],
    *,
    due: datetime | None = None,
    due_key: UUID | None = None,
) -> bool:
    """A scheduled producer must reuse the stable bucket and event identity."""
    from app.jobs.registry import EVENTS

    if event.kind not in EVENTS or set(handlers) != set(EVENTS[event.kind]):
        raise ValueError("unregistered event or omitted consumer")
    if not handlers or len(set(handlers)) != len(handlers):
        raise ValueError("declare mandatory consumers")
    if due is not None and (due.tzinfo is None or due_key is None):
        raise ValueError("missing scheduling bucket")
    return bool(
        await session.scalar(
            text("""
        SELECT infra.enqueue(:event_id,:stream,:seq,:kind,:resource_id,:version,
        :occurred_at,CAST(:handlers AS text[]),:bucket,:due)
    """),
            {
                **event.model_dump(),
                "handlers": list(handlers),
                "bucket": due_key or event.event_id,
                "due": due or event.occurred_at,
            },
        )
    )
