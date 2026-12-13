"""Spawned test worker entrypoint for S09 foundation checkpoint."""

from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path
from uuid import uuid4

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

ROOT = Path(__file__).resolve().parents[3]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from app.core.db.runtime import Database  # noqa: E402
from app.core.outbox.events import Event  # noqa: E402
from app.jobs.queue import claim, dispatch, schedule  # noqa: E402
from app.jobs.registry import EVENTS, Handler  # noqa: E402

FOUNDATION_EVENT_KIND = "foundation.recorded"
FOUNDATION_HANDLER = "foundation.effect"


async def foundation_effect(session: AsyncSession, event: Event) -> None:
    await session.execute(
        text(
            "INSERT INTO public.foundation_effects(event_id, resource_id) "
            "VALUES (:event_id, :resource_id)"
        ),
        {"event_id": event.event_id, "resource_id": event.resource_id},
    )


def register_foundation_handlers() -> dict[str, Handler]:
    EVENTS[FOUNDATION_EVENT_KIND] = (FOUNDATION_HANDLER,)
    return {FOUNDATION_HANDLER: Handler(foundation_effect)}


def run_worker_process(
    env_vars: dict[str, str],
    ready_file: str,
    stop_file: str,
    crash_dir: str | None = None,
) -> None:
    """Run an isolated worker process with DB_WORKER_PASSWORD only."""
    for forbidden in ("DB_MIGRATOR_PASSWORD", "POSTGRES_PASSWORD", "DB_API_PASSWORD"):
        os.environ.pop(forbidden, None)
    os.environ.update(env_vars)

    async def main() -> None:
        handlers = register_foundation_handlers()
        if crash_dir is not None:

            async def crash_deliver(event: Event) -> None:
                Path(crash_dir, "delivery").write_text(str(event.event_id), encoding="utf-8")
                Path(crash_dir, "claimed").touch()
                await asyncio.Event().wait()

            handlers = {FOUNDATION_HANDLER: Handler(foundation_effect, crash_deliver)}
        db = Database("worker")
        try:
            Path(ready_file).touch()
            while not Path(stop_file).exists():
                promoted = await schedule(db)
                item = await claim(db)
                if item is not None:
                    await dispatch(db, item, handlers)
                    continue
                if promoted:
                    continue
                await asyncio.sleep(0.05)
        finally:
            await db.engine.dispose()

    with asyncio.Runner(
        loop_factory=asyncio.SelectorEventLoop if sys.platform == "win32" else None
    ) as runner:
        runner.run(main())


async def race_two_schedulers(worker_a: Database, worker_b: Database) -> tuple[int, int]:
    """Race two concurrent scheduler instances against the same PostgreSQL database."""
    first, second = await asyncio.gather(schedule(worker_a), schedule(worker_b))
    return first, second


def make_probe_event(stream_id: str | None = None) -> Event:
    from datetime import UTC, datetime
    from uuid import UUID

    return Event(
        event_id=uuid4(),
        stream=UUID(stream_id) if stream_id else uuid4(),
        seq=1,
        kind=FOUNDATION_EVENT_KIND,
        resource_id=uuid4(),
        version=1,
        occurred_at=datetime.now(UTC),
    )
