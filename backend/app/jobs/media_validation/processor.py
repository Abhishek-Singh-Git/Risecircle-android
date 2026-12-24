"""Deliver outside the queue transaction, then verify completion before settlement."""

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.adapters.storage import StoragePort
from app.core.db.runtime import Database
from app.core.outbox.events import Event
from app.domains.media.assets.service import process_validation_intent


def check_event(event: Event) -> None:
    if (
        event.kind != "media.validation.requested"
        or event.stream != event.resource_id
        or event.version != 1
        or event.seq != 1
    ):
        raise ValueError("invalid media validation event")


async def deliver_validation(db: Database, storage: StoragePort, event: Event) -> None:
    check_event(event)
    await process_validation_intent(db, storage, intent_id=event.resource_id)


async def media_validation_effect(session: AsyncSession, event: Event) -> None:
    check_event(event)
    await session.execute(text("SELECT set_config('rise.scope', 'worker:media', true)"))
    state = await session.scalar(
        text("SELECT state FROM media.media_intents WHERE id = :id FOR UPDATE"),
        {"id": event.resource_id},
    )
    if state not in {"ready", "rejected", "expired", "deleted"}:
        raise RuntimeError("media validation incomplete")
