"""Live delivery checks run inside the S04 Testcontainers harness."""

import asyncio
import multiprocessing
import tempfile
from pathlib import Path
from uuid import uuid4

import psycopg
import pytest
from sqlalchemy import text
from sqlalchemy.exc import ProgrammingError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db.runtime import Database
from app.core.outbox.events import Event, enqueue
from app.core.security.context import Actor, scoped
from app.jobs.queue import LostLease, claim, dispatch, finish, manage, schedule, settle
from app.jobs.registry import EVENTS, Handler

NAME = "test.delivery"


async def effect(session: AsyncSession, event: Event) -> None:
    await session.execute(text("INSERT INTO public.delivered VALUES(:e)"), {"e": event.event_id})


def crash_worker(directory: str) -> None:
    async def run() -> None:
        db = Database("worker")
        item = await claim(db)
        assert item

        async def send(event: Event) -> None:
            Path(directory, "delivery").write_text(str(event.event_id))
            Path(directory, "ready").touch()
            await asyncio.Event().wait()

        await dispatch(db, item, {NAME: Handler(effect, send)})

    with asyncio.Runner(loop_factory=asyncio.SelectorEventLoop) as runner:
        runner.run(run())


async def exercise_queue(admin: psycopg.Connection[tuple[object, ...]]) -> None:
    api = Database()
    a, b = Database("worker"), Database("worker")
    actor = Actor(uuid4())
    event = Event.model_validate_json(
        (Path(__file__).resolve().parents[3] / "quality/fixtures/jobs/event.json").read_bytes()
    )
    EVENTS[event.kind] = (NAME,)
    admin.execute("CREATE TABLE public.delivered(event_id uuid)")
    admin.execute("GRANT INSERT ON public.delivered TO worker")
    try:
        with pytest.raises(ValueError):
            async with scoped(api, actor, "test.write", event.stream) as session:
                assert await enqueue(session, event, (NAME,))
                assert await schedule(a) == 0
                assert await claim(b) is None
                raise ValueError
        assert admin.execute("SELECT count(*) FROM infra.outbox_events").fetchone() == (0,)
        async with scoped(api, actor, "test.write", event.stream) as session:
            assert await enqueue(session, event, (NAME,))
            assert not await enqueue(session, event, (NAME,))
        with pytest.raises(ProgrammingError):
            await claim(api)
        with pytest.raises(ProgrammingError):
            async with a.transaction() as session:
                await session.execute(text("UPDATE infra.jobs SET attempt=0"))
        assert sum(await asyncio.gather(schedule(a), schedule(b))) == 1
        with tempfile.TemporaryDirectory() as folder:
            child = multiprocessing.get_context("spawn").Process(
                target=crash_worker, args=(folder,)
            )
            child.start()
            try:
                async with asyncio.timeout(25):
                    while not Path(folder, "ready").exists():
                        assert child.is_alive()
                        await asyncio.sleep(0.1)
                assert Path(folder, "delivery").read_text() == str(event.event_id)
                assert await claim(b) is None
            finally:
                child.kill()
                child.join(5)
            assert not child.is_alive()
        admin.execute("UPDATE infra.jobs SET expires=now()-interval '1 second'")
        leases = await asyncio.gather(claim(a), claim(b))
        assert leases.count(None) == 1
        stale = next(x for x in leases if x is not None)
        async with a.transaction() as session:
            assert await settle(session, stale, "heartbeat")
        admin.execute("UPDATE infra.jobs SET expires=now()-interval '1 second'")
        current = await claim(b)
        assert current and current.token != stale.token
        with pytest.raises(LostLease):
            await finish(a, stale, Handler(effect))

        async def abort(session: AsyncSession, message: Event) -> None:
            await effect(session, message)
            raise ValueError("rollback effect")

        with pytest.raises(ValueError):
            await finish(b, current, Handler(abort))
        assert admin.execute("SELECT count(*) FROM public.delivered").fetchone() == (0,)
        await finish(b, current, Handler(effect))
        with pytest.raises(LostLease):
            await finish(a, current, Handler(effect))
        assert admin.execute("SELECT count(*) FROM public.delivered").fetchone() == (1,)
        assert admin.execute("SELECT count(*) FROM infra.handler_receipts").fetchone() == (1,)
        poison = event.model_copy(update={"event_id": uuid4(), "seq": 2})
        async with scoped(api, actor, "test.write", event.stream) as session:
            await enqueue(session, poison, (NAME,))
        assert await schedule(a) == 1

        async def poison_effect(session: AsyncSession, message: Event) -> None:
            raise ValueError("untrusted failure detail")

        for attempt in range(1, 9):
            item = await claim(a)
            assert item and item.tries == attempt
            await dispatch(a, item, {} if attempt == 1 else {NAME: Handler(poison_effect)})
            if attempt < 8:
                assert admin.execute("""
                    SELECT due>now()-interval '5 seconds' AND due<=now()+interval '300 seconds'
                    FROM infra.jobs WHERE state='ready'
                """).fetchone() == (True,)
            admin.execute("UPDATE infra.jobs SET due=now() WHERE state='ready'")
        assert admin.execute("SELECT count(*) FROM infra.jobs WHERE state='dead'").fetchone() == (
            1,
        )
        assert item is not None
        assert await manage(b, actor, event.stream, item.job, "redrive")
        replay = await claim(a)
        assert replay and replay.tries == 1
        assert await manage(b, actor, event.stream, item.job, "revoke")
        with pytest.raises(LostLease):
            await finish(a, replay, Handler(effect))
        assert admin.execute(
            "SELECT count(*) FROM infra.audit_events WHERE operation='jobs.redrive'"
        ).fetchone() == (1,)
        async with b.transaction() as session:
            assert await session.scalar(text("SELECT count(*) FROM infra.queue_status")) == 2
        with admin.transaction():
            admin.execute("SET LOCAL ROLE rise_purge")
            assert admin.execute("SELECT infra.purge_events(now())").fetchone() == (0,)
    finally:
        EVENTS.pop(event.kind)
        for db in (api, a, b):
            await db.engine.dispose()
