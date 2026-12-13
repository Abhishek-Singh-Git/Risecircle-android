"""Disposable full-stack foundation harness (PostgreSQL + Redis + 2 TLS ASGI + 2 workers)."""

from __future__ import annotations

import asyncio
import multiprocessing
import os
import secrets
import socket
import ssl
import sys
import tempfile
import time
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager, suppress
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx
import psycopg
import uvicorn
from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from fastapi import FastAPI
from psycopg import sql
from sqlalchemy import text
from testcontainers.core.container import DockerContainer

ROOT = Path(__file__).resolve().parents[3]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.core.db.runtime import Database  # noqa: E402
from app.core.http.boundary import PUBLIC  # noqa: E402
from app.core.security.context import Actor  # noqa: E402
from app.jobs.registry import EVENTS  # noqa: E402

from .fixture_app import (  # noqa: E402
    FOUNDATION_EVENT_KIND,
    FOUNDATION_HANDLER,
    DropHook,
    TokenAuthority,
    create_foundation_app,
    wrap_authenticated_asgi,
)
from .tls import EphemeralTls, generate_loopback_tls  # noqa: E402
from .worker_proc import run_worker_process  # noqa: E402


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


POSTGRES_IMAGE = "postgres:17.6-bookworm"
REDIS_IMAGE = "redis:7.4.12-bookworm"


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


class _DropTcpProxy:
    """TCP pass-through proxy allowing deterministic mid-response socket aborts after DB commit."""

    def __init__(self, target_port: int) -> None:
        self.target_port = target_port
        self.listen_port = _free_port()
        self._server: asyncio.AbstractServer | None = None
        self._writers: set[asyncio.StreamWriter] = set()
        self._tasks: set[asyncio.Task[None]] = set()

    async def start(self) -> None:
        self._server = await asyncio.start_server(
            self._handle, host="127.0.0.1", port=self.listen_port
        )

    async def abort_active(self) -> None:
        for writer in list(self._writers):
            writer.transport.abort()
        await asyncio.sleep(0.05)

    async def _handle(
        self, client_reader: asyncio.StreamReader, client_writer: asyncio.StreamWriter
    ) -> None:
        self._writers.add(client_writer)
        up_writer: asyncio.StreamWriter | None = None
        try:
            up_reader, up_writer = await asyncio.open_connection("127.0.0.1", self.target_port)

            async def pump(src: asyncio.StreamReader, dst: asyncio.StreamWriter) -> None:
                try:
                    while chunk := await src.read(65536):
                        dst.write(chunk)
                        await dst.drain()
                except (OSError, asyncio.CancelledError):
                    pass
                finally:
                    with suppress(OSError):
                        dst.close()

            t1 = asyncio.create_task(pump(client_reader, up_writer))
            t2 = asyncio.create_task(pump(up_reader, client_writer))
            self._tasks.update({t1, t2})
            try:
                await asyncio.gather(t1, t2, return_exceptions=True)
            finally:
                self._tasks.difference_update({t1, t2})
        except OSError:
            pass
        finally:
            self._writers.discard(client_writer)
            for w in (client_writer, up_writer):
                if w is not None:
                    with suppress(OSError):
                        w.close()

    async def stop(self) -> None:
        if self._server is not None:
            self._server.close()
            await self._server.wait_closed()
        for writer in list(self._writers):
            writer.transport.abort()
        for task in list(self._tasks):
            task.cancel()
        if self._tasks:
            await asyncio.gather(*self._tasks, return_exceptions=True)


@dataclass
class WorkerHandle:
    process: multiprocessing.context.SpawnProcess
    stop_file: Path

    def kill(self) -> None:
        if self.process.is_alive():
            self.process.kill()
            self.process.join(5)

    def stop(self) -> None:
        self.stop_file.touch()
        self.process.join(10)
        if self.process.is_alive():
            self.process.kill()
            self.process.join(5)


@dataclass
class FoundationStack:
    admin: psycopg.Connection[tuple[object, ...]]
    redis_box: DockerContainer
    tls: EphemeralTls
    tokens: TokenAuthority
    asgi1_port: int
    asgi2_port: int
    drop_hook: DropHook
    worker_env: dict[str, str]
    workdir: Path
    _workers: list[WorkerHandle]

    def issue_token(self, actor: Actor) -> str:
        return self.tokens.issue(actor)

    def arm_drop_after_commit(self) -> None:
        self.drop_hook.armed = True

    def stop_redis(self) -> None:
        self.redis_box.get_wrapped_container().stop(timeout=1)

    def spawn_worker(self, *, crash_dir: Path | None = None) -> WorkerHandle:
        idx = len(self._workers) + 1
        ready = self.workdir / f"worker-{idx}.ready"
        stop = self.workdir / f"worker-{idx}.stop"
        ctx = multiprocessing.get_context("spawn")
        proc = ctx.Process(
            target=run_worker_process,
            args=(
                self.worker_env,
                str(ready),
                str(stop),
                str(crash_dir) if crash_dir is not None else None,
            ),
        )
        proc.start()
        deadline = time.monotonic() + 20
        while not ready.exists():
            if not proc.is_alive():
                raise RuntimeError(f"worker exited early with code {proc.exitcode}")
            if time.monotonic() > deadline:
                proc.kill()
                raise TimeoutError("worker startup timed out")
            time.sleep(0.05)
        handle = WorkerHandle(proc, stop)
        self._workers.append(handle)
        return handle

    def stop_all_workers(self) -> None:
        for handle in self._workers:
            handle.stop()

    def client(self, port: int, token: str | None = None) -> httpx.AsyncClient:
        headers = {"Host": f"localhost:{port}"}
        if token is not None:
            headers["Authorization"] = f"Bearer {token}"
        return httpx.AsyncClient(
            base_url=f"https://localhost:{port}",
            headers=headers,
            verify=ssl.create_default_context(cafile=str(self.tls.cert_path)),
            trust_env=False,
            timeout=10.0,
        )


async def _start_uvicorn(
    asgi: Callable[..., Any], port: int, tls: EphemeralTls
) -> tuple[uvicorn.Server, asyncio.Task[None]]:
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.bind(("127.0.0.1", port))
    sock.listen(64)
    config = uvicorn.Config(
        asgi,
        access_log=False,
        proxy_headers=False,
        log_config=None,
        lifespan="on",
        ssl_certfile=str(tls.cert_path),
        ssl_keyfile=str(tls.key_path),
    )
    server = uvicorn.Server(config)
    task = asyncio.create_task(server.serve(sockets=[sock]))
    try:
        async with asyncio.timeout(15):
            while not server.started:
                if task.done():
                    await task
                    raise RuntimeError("uvicorn server failed to start")
                await asyncio.sleep(0.02)
    except Exception:
        server.should_exit = True
        with suppress(Exception):
            await asyncio.wait_for(task, 5)
        sock.close()
        raise
    return server, task


def _wait_postgres(host_port: int, password: str) -> psycopg.Connection[tuple[object, ...]]:
    for _ in range(60):
        try:
            return psycopg.connect(
                host="127.0.0.1",
                port=host_port,
                user="postgres",
                password=password,
                dbname="rise_test",
                connect_timeout=2,
                autocommit=True,
            )
        except psycopg.OperationalError:
            time.sleep(0.5)
    raise RuntimeError("disposable PostgreSQL unavailable")


def _install_foundation_tables(admin: psycopg.Connection[tuple[object, ...]]) -> None:
    admin.execute("""
        CREATE TABLE public.foundation_records (
            id uuid PRIMARY KEY,
            actor_id uuid NOT NULL,
            label text NOT NULL,
            version integer NOT NULL DEFAULT 1,
            created_at timestamptz NOT NULL DEFAULT now()
        )
    """)
    admin.execute("ALTER TABLE public.foundation_records ENABLE ROW LEVEL SECURITY")
    admin.execute("ALTER TABLE public.foundation_records FORCE ROW LEVEL SECURITY")
    admin.execute("""
        CREATE POLICY foundation_records_actor ON public.foundation_records
        TO api, worker
        USING (actor_id::text = current_setting('rise.actor', true))
        WITH CHECK (actor_id::text = current_setting('rise.actor', true))
    """)
    admin.execute("GRANT SELECT, INSERT ON public.foundation_records TO api, worker")
    admin.execute("""
        CREATE TABLE public.foundation_effects (
            event_id uuid PRIMARY KEY,
            resource_id uuid NOT NULL,
            delivered_at timestamptz NOT NULL DEFAULT now()
        )
    """)
    admin.execute("GRANT SELECT, INSERT ON public.foundation_effects TO worker")
    admin.execute("GRANT SELECT ON public.foundation_effects TO api")


def run_migration_matrix(admin: psycopg.Connection[tuple[object, ...]]) -> None:
    """Rehearse Alembic fresh upgrade, populated upgrades, drift check and downgrade/re-upgrade."""
    alembic_cfg = Config(str(BACKEND / "alembic.ini"))
    alembic_cfg.set_main_option("script_location", str(BACKEND / "migrations"))
    _require(
        ScriptDirectory.from_config(alembic_cfg).get_heads() == ["s15_001"],
        "unexpected Alembic heads",
    )
    command.upgrade(alembic_cfg, "s04_001")
    command.upgrade(alembic_cfg, "s05_001")
    admin.execute("CREATE TABLE public.matrix_sentinel(id integer PRIMARY KEY)")
    admin.execute("INSERT INTO public.matrix_sentinel VALUES (42)")
    command.upgrade(alembic_cfg, "s06_001")
    _require(
        admin.execute("SELECT id FROM public.matrix_sentinel").fetchone() == (42,),
        "sentinel missing after s06_001 upgrade",
    )
    admin.execute(
        "INSERT INTO infra.outbox_events VALUES "
        "(gen_random_uuid(), gen_random_uuid(), 1, 'foundation.probe', gen_random_uuid(), 1, now())"
    )
    command.upgrade(alembic_cfg, "head")
    command.downgrade(alembic_cfg, "s06_001")
    command.upgrade(alembic_cfg, "head")
    _require(
        admin.execute("SELECT count(*) FROM infra.outbox_events").fetchone() == (1,),
        "outbox row missing after downgrade/re-upgrade",
    )
    admin.execute("DELETE FROM infra.outbox_events WHERE kind='foundation.probe'")
    _require(
        admin.execute("SELECT id FROM public.matrix_sentinel").fetchone() == (42,),
        "sentinel missing after head re-upgrade",
    )
    admin.execute("DROP TABLE public.matrix_sentinel")
    command.check(alembic_cfg)


@asynccontextmanager
async def foundation_stack(
    *,
    run_matrix: bool = True,
    start_workers: bool = True,
    safety_limit: int = 2,
) -> AsyncIterator[FoundationStack]:
    """Provision disposable PostgreSQL + Redis + 2 TLS ASGI servers + test workers."""
    saved_env = os.environ.copy()
    saved_public = PUBLIC.copy()
    saved_events = EVENTS.copy()
    with tempfile.TemporaryDirectory(prefix="rise-s09-stack-") as tmp_str:
        workdir = Path(tmp_str)
        tls = generate_loopback_tls(workdir)
        pg_secret = secrets.token_hex(32)
        redis_secret = secrets.token_hex(32)
        limit_key = secrets.token_hex(32)
        token_key = secrets.token_bytes(32)
        mutation_key = secrets.token_bytes(32)

        os.environ["APP_ENV"] = "test"
        os.environ["RISECIRCLE_HTTP_HOST"] = "localhost"
        os.environ["DB_HOST"] = "127.0.0.1"
        os.environ["REDIS_HOST"] = "127.0.0.1"
        os.environ["REDIS_PASSWORD"] = redis_secret
        os.environ["LIMIT_HMAC_KEY"] = limit_key
        os.environ["SAFETY_LIMIT_PER_MINUTE"] = str(safety_limit)
        os.environ.pop("TRUSTED_PROXY_CIDRS", None)
        os.environ.pop("APP_SECRET", None)
        os.environ.pop("POSTGRES_PASSWORD", None)
        os.environ.pop("DB_MIGRATOR_PASSWORD", None)

        pg_box = (
            DockerContainer(POSTGRES_IMAGE)
            .with_exposed_ports(5432)
            .with_env("POSTGRES_PASSWORD", pg_secret)
            .with_env("POSTGRES_DB", "rise_test")
        )
        redis_box = (
            DockerContainer(REDIS_IMAGE)
            .with_exposed_ports(6379)
            .with_command(
                [
                    "redis-server",
                    "--requirepass",
                    redis_secret,
                    "--save",
                    "",
                    "--appendonly",
                    "no",
                ]
            )
        )

        proxy: _DropTcpProxy | None = None
        servers: list[tuple[uvicorn.Server, asyncio.Task[None], FastAPI]] = []
        workers: list[WorkerHandle] = []
        admin: psycopg.Connection[tuple[object, ...]] | None = None
        try:
            with pg_box, redis_box:
                pg_port = int(pg_box.get_exposed_port(5432))
                redis_port = int(redis_box.get_exposed_port(6379))
                os.environ["DB_PORT"] = str(pg_port)
                os.environ["REDIS_PORT"] = str(redis_port)

                admin = _wait_postgres(pg_port, pg_secret)
                admin.execute((ROOT / "ops/compose/bootstrap.sql").read_text(encoding="utf-8"))
                passwords: dict[str, str] = {}
                for role in ("api", "worker", "restricted_admin", "migrator"):
                    pw = secrets.token_hex(32)
                    passwords[role] = pw
                    os.environ[f"DB_{role.upper()}_PASSWORD"] = pw
                    admin.execute(
                        sql.SQL("ALTER ROLE {} PASSWORD {}").format(
                            sql.Identifier(role), sql.Literal(pw)
                        )
                    )

                if run_matrix:
                    run_migration_matrix(admin)
                else:
                    alembic_cfg = Config(str(BACKEND / "alembic.ini"))
                    alembic_cfg.set_main_option("script_location", str(BACKEND / "migrations"))
                    command.upgrade(alembic_cfg, "head")
                    command.check(alembic_cfg)

                _install_foundation_tables(admin)
                os.environ.pop("DB_MIGRATOR_PASSWORD", None)
                EVENTS[FOUNDATION_EVENT_KIND] = (FOUNDATION_HANDLER,)

                tokens = TokenAuthority(token_key)
                raw_asgi1_port = _free_port()
                proxy = _DropTcpProxy(raw_asgi1_port)
                await proxy.start()
                drop_hook = DropHook(drop_connection=proxy.abort_active)
                asgi2_port = _free_port()

                app1 = create_foundation_app(
                    tokens=tokens, secret=mutation_key, drop_hook=drop_hook
                )
                app2 = create_foundation_app(tokens=tokens, secret=mutation_key, drop_hook=None)

                s1, t1 = await _start_uvicorn(
                    wrap_authenticated_asgi(app1, tokens), raw_asgi1_port, tls
                )
                servers.append((s1, t1, app1))
                s2, t2 = await _start_uvicorn(
                    wrap_authenticated_asgi(app2, tokens), asgi2_port, tls
                )
                servers.append((s2, t2, app2))

                # Confirm Redis is ready via app2's admission client before returning.
                async with asyncio.timeout(20):
                    while True:
                        try:
                            info = await app2.state.admission.client.info("server")
                            _require(
                                info["redis_version"] == "7.4.12",
                                f"unexpected redis version: {info.get('redis_version')}",
                            )
                            break
                        except Exception:
                            await asyncio.sleep(0.1)

                worker_env = {
                    "APP_ENV": "test",
                    "DB_HOST": "127.0.0.1",
                    "DB_PORT": str(pg_port),
                    "DB_WORKER_PASSWORD": passwords["worker"],
                }
                handle = FoundationStack(
                    admin=admin,
                    redis_box=redis_box,
                    tls=tls,
                    tokens=tokens,
                    asgi1_port=proxy.listen_port,
                    asgi2_port=asgi2_port,
                    drop_hook=drop_hook,
                    worker_env=worker_env,
                    workdir=workdir,
                    _workers=workers,
                )
                if start_workers:
                    handle.spawn_worker()
                    handle.spawn_worker()
                try:
                    yield handle
                finally:
                    handle.stop_all_workers()
        finally:
            for server, task, _ in reversed(servers):
                server.should_exit = True
                with suppress(Exception):
                    await asyncio.wait_for(task, 5)
            if proxy is not None:
                await proxy.stop()
            if admin is not None:
                with suppress(Exception):
                    admin.close()
            PUBLIC.clear()
            PUBLIC.update(saved_public)
            EVENTS.clear()
            EVENTS.update(saved_events)
            os.environ.clear()
            os.environ.update(saved_env)


async def verify_pooled_isolation(admin: psycopg.Connection[tuple[object, ...]]) -> None:
    """Confirm pooled api connections leave zero RLS carryover and deny missing actor."""
    db = Database("api")
    try:
        async with db.transaction() as session:
            pid1 = await session.scalar(text("SELECT pg_backend_pid()"))
            _require(
                await session.scalar(text("SELECT count(*) FROM public.foundation_records")) == 0,
                "non-empty records without actor context",
            )
        async with db.transaction() as session:
            pid2 = await session.scalar(text("SELECT pg_backend_pid()"))
            _require(pid1 == pid2, "connection pool did not reuse backend")
            _require(
                await session.scalar(text("SELECT count(*) FROM public.foundation_records")) == 0,
                "RLS actor context carried over across pooled transactions",
            )
        rls_row = admin.execute(
            "SELECT relrowsecurity AND relforcerowsecurity FROM pg_class "
            "WHERE oid='public.foundation_records'::regclass"
        ).fetchone()
        _require(rls_row == (True,), "foundation_records must enforce FORCE RLS")
    finally:
        await db.engine.dispose()
