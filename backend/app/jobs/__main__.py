import argparse
import asyncio
import logging
import os
import signal
import sys
import time
from datetime import UTC, datetime

from sqlalchemy import text

from app.adapters.fcm.port import build_fcm_adapter
from app.adapters.mail.port import build_mail_adapter
from app.adapters.storage import StoragePort, build_storage_adapter
from app.core.config import ConfigurationError, Environment, load_settings
from app.core.db.runtime import Database, database_url
from app.core.lifecycle.retention import run_retention_sweep
from app.core.limits.service import cleanup
from app.domains.challenges.resolution.service import settle_due_reviews
from app.domains.challenges.service import register_challenge_notifications
from app.domains.identity.security import otp_key
from app.domains.media.assets.service import sweep_unattached_assets
from app.domains.support.service import register_support_safety
from app.jobs.boundaries.processor import process_due_boundaries_tick
from app.jobs.challenge_cleanup.processor import run_challenge_list_cleanup
from app.jobs.disputes.processor import check_overdue_disputes
from app.jobs.log_evaluation.processor import reconcile_due_log_attempts
from app.jobs.orphans.processor import sweep_orphan_uploads
from app.jobs.purge.processor import run_media_purge_sweep
from app.jobs.queue import claim, dispatch, schedule
from app.jobs.registry import Handler, installed, missing
from app.jobs.week_close.processor import close_due_weeks

_SWEEP_INTERVAL_SECONDS = 60.0
_RETENTION_INTERVAL_SECONDS = 3600.0
_ONCE_MAX_PROMOTE_BATCHES = 10
_ONCE_MAX_WORKER_ITEMS = 50


def _should_run_retention_now() -> bool:
    if os.getenv("RUN_RETENTION_SWEEP", "").strip().lower() == "true":
        return True
    return datetime.now(UTC).minute == 0


async def _purge_expired_identity(db: Database) -> None:
    async with asyncio.timeout(5), db.transaction() as session:
        await session.execute(text("SELECT identity.purge_expired_pending(100)"))
        await session.execute(text("SELECT identity.purge_expired_reset_grants(100)"))


async def _purge_expired_sessions(db: Database) -> None:
    async with asyncio.timeout(5), db.transaction() as session:
        await session.execute(text("SELECT sessions.purge_expired_sessions(100)"))


async def _run_retention_tick(db: Database) -> dict[str, int]:
    async with asyncio.timeout(30), db.transaction() as session:
        return await run_retention_sweep(session, kind="all")


def validate_worker_readiness(mode: str) -> StoragePort | None:
    """Validate isolated credentials and required external adapters before running."""
    settings = load_settings()
    if any(
        os.getenv(key) for key in ("DB_MIGRATOR_PASSWORD", "POSTGRES_PASSWORD", "DB_API_PASSWORD")
    ):
        raise RuntimeError("worker credentials must be isolated")
    # Validate DB_WORKER_PASSWORD, DB_HOST, DB_PORT, DB_NAME, DB_SSLMODE without connecting.
    database_url("worker")

    if settings.environment in {Environment.STAGE, Environment.PROD}:
        if settings.app_secret is None:
            raise ConfigurationError("APP_SECRET is required in stage/prod workers")
        if mode == "worker":
            otp_key()
            storage = build_storage_adapter(settings.environment, required=True)
            build_mail_adapter()
            build_fcm_adapter()
            return storage
        return None

    if mode == "worker":
        return build_storage_adapter(settings.environment, required=False)
    return None


async def _run_scheduler_once(db: Database) -> None:
    for _ in range(_ONCE_MAX_PROMOTE_BATCHES):
        if not await schedule(db):
            break
    await cleanup(db)
    await _purge_expired_identity(db)
    await _purge_expired_sessions(db)
    await process_due_boundaries_tick(db)
    await settle_due_reviews(db)
    await reconcile_due_log_attempts(db)
    await run_challenge_list_cleanup(db)
    await check_overdue_disputes(db)
    await close_due_weeks(db)
    if _should_run_retention_now():
        await _run_retention_tick(db)


async def _run_worker_once(
    db: Database,
    storage: StoragePort | None,
    handlers: dict[str, Handler],
) -> None:
    if storage is not None:
        await sweep_orphan_uploads(db, storage)
        await sweep_unattached_assets(db, storage)
        await run_media_purge_sweep(db, storage)
    for _ in range(_ONCE_MAX_WORKER_ITEMS):
        item = await claim(db)
        if item is None:
            break
        await dispatch(db, item, handlers)


async def serve(mode: str, *, once: bool = False) -> None:
    storage = validate_worker_readiness(mode)
    stop = asyncio.Event()
    if not once:
        loop = asyncio.get_running_loop()
        for sig in (signal.SIGINT, signal.SIGTERM):
            signal.signal(sig, lambda *_: loop.call_soon_threadsafe(stop.set))
    for name in sorted(missing()):
        logging.warning("Pending obligation %s", name)
    if mode == "worker":
        register_challenge_notifications()
        register_support_safety()
    db = Database("worker")
    handlers = installed(media=(db, storage) if storage is not None else None)
    last_sweep: float | None = None
    last_retention: float | None = None
    try:
        if once:
            if mode == "scheduler":
                await _run_scheduler_once(db)
            else:
                await _run_worker_once(db, storage, handlers)
            return
        while not stop.is_set():
            try:
                now_mono = time.monotonic()
                if mode == "scheduler":
                    promoted = await schedule(db)
                    await cleanup(db)
                    await _purge_expired_identity(db)
                    await _purge_expired_sessions(db)
                    await process_due_boundaries_tick(db)
                    if last_sweep is None or (now_mono - last_sweep) >= _SWEEP_INTERVAL_SECONDS:
                        last_sweep = now_mono
                        await settle_due_reviews(db)
                        await reconcile_due_log_attempts(db)
                        await run_challenge_list_cleanup(db)
                        await check_overdue_disputes(db)
                        await close_due_weeks(db)
                    if (
                        last_retention is None
                        or (now_mono - last_retention) >= _RETENTION_INTERVAL_SECONDS
                    ):
                        last_retention = now_mono
                        await _run_retention_tick(db)
                    if promoted:
                        continue
                else:
                    if storage is not None and (
                        last_sweep is None or (now_mono - last_sweep) >= _SWEEP_INTERVAL_SECONDS
                    ):
                        last_sweep = now_mono
                        await sweep_orphan_uploads(db, storage)
                        await sweep_unattached_assets(db, storage)
                        await run_media_purge_sweep(db, storage)
                    if item := await claim(db):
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
    parser.add_argument(
        "--once",
        action="store_true",
        help="Run a single scheduler or worker pass and exit (for cron job hosting).",
    )
    args = parser.parse_args()
    with asyncio.Runner(
        loop_factory=asyncio.SelectorEventLoop if sys.platform == "win32" else None
    ) as runner:
        runner.run(serve(args.mode, once=args.once))
