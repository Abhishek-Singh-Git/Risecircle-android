import argparse
import asyncio
import logging
import os
import signal
import sys

from sqlalchemy import text

from app.adapters.storage.local import configured_storage
from app.core.config import Environment, load_settings
from app.core.db.runtime import Database
from app.core.limits.service import cleanup
from app.jobs.boundaries.processor import process_due_boundaries_tick
from app.jobs.queue import claim, dispatch, schedule
from app.jobs.registry import installed, missing


async def _purge_expired_identity(db: Database) -> None:
    async with asyncio.timeout(5), db.transaction() as session:
        await session.execute(text("SELECT identity.purge_expired_pending(100)"))
        await session.execute(text("SELECT identity.purge_expired_reset_grants(100)"))


async def _purge_expired_sessions(db: Database) -> None:
    async with asyncio.timeout(5), db.transaction() as session:
        await session.execute(text("SELECT sessions.purge_expired_sessions(100)"))


async def serve(mode: str) -> None:
    if load_settings().environment not in {Environment.LOCAL, Environment.TEST}:
        raise RuntimeError("release gates closed")
    if any(
        os.getenv(key) for key in ("DB_MIGRATOR_PASSWORD", "POSTGRES_PASSWORD", "DB_API_PASSWORD")
    ):
        raise RuntimeError("worker credentials must be isolated")
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, lambda *_: loop.call_soon_threadsafe(stop.set))
    for name in sorted(missing()):
        logging.warning("Pending obligation %s", name)
    storage = configured_storage() if mode == "worker" else None
    db = Database("worker")
    handlers = installed(media=(db, storage) if storage is not None else None)
    try:
        while not stop.is_set():
            try:
                if mode == "scheduler":
                    promoted = await schedule(db)
                    await cleanup(db)
                    await _purge_expired_identity(db)
                    await _purge_expired_sessions(db)
                    await process_due_boundaries_tick(db)
                    if promoted:
                        continue
                elif item := await claim(db):
                    await dispatch(db, item, handlers)
                    continue
            except Exception:
                logging.error("Queue iteration failed")
            try:
                await asyncio.wait_for(stop.wait(), 1)
            except TimeoutError:
                pass
    finally:
        await db.engine.dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=("scheduler", "worker"))
    with asyncio.Runner(
        loop_factory=asyncio.SelectorEventLoop if sys.platform == "win32" else None
    ) as runner:
        runner.run(serve(parser.parse_args().mode))
