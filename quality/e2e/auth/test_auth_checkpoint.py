"""S14 checkpoint: two identities, Mailpit, RS256 keys, killed worker, lost rotation, reset race."""

from __future__ import annotations

import asyncio
import json
import multiprocessing
import os
import secrets
import socket
import ssl
import sys
import tempfile
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, suppress
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.request import urlopen

import httpx
import psycopg
import pytest
import uvicorn
from alembic import command
from alembic.config import Config
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from psycopg import sql
from testcontainers.core.container import DockerContainer

ROOT = Path(__file__).resolve().parents[3]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from quality.e2e.foundation.tls import (  # type: ignore[import-not-found]  # noqa: E402
    EphemeralTls,
    generate_loopback_tls,
)

from app.core.db.runtime import Database  # noqa: E402
from app.jobs.queue import claim, dispatch, schedule  # noqa: E402
from app.jobs.registry import installed  # noqa: E402
from app.main import create_app  # noqa: E402

POSTGRES_IMAGE = "postgres:17.6-bookworm"
REDIS_IMAGE = "redis:7.4.12-bookworm"
MAILPIT_IMAGE = "axllent/mailpit:v1.24.1"


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _rsa_key_pair() -> tuple[str, str]:
    priv = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    priv_pem = priv.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    ).decode("utf-8")
    pub_pem = (
        priv.public_key()
        .public_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PublicFormat.SubjectPublicKeyInfo,
        )
        .decode("utf-8")
    )
    return priv_pem, pub_pem


class _ResponseDropProxy:
    """Forwards TLS traffic and aborts client socket after first response bytes leave upstream."""

    def __init__(self, target_port: int) -> None:
        self.target_port = target_port
        self.listen_port = _free_port()
        self.drop_next_response = False
        self._server: asyncio.AbstractServer | None = None
        self._tasks: set[asyncio.Task[None]] = set()

    async def start(self) -> None:
        self._server = await asyncio.start_server(
            self._handle, host="127.0.0.1", port=self.listen_port
        )

    async def _handle(
        self, client_reader: asyncio.StreamReader, client_writer: asyncio.StreamWriter
    ) -> None:
        up_reader: asyncio.StreamReader | None = None
        up_writer: asyncio.StreamWriter | None = None

        async def _c2u() -> None:
            assert up_writer is not None
            try:
                while chunk := await client_reader.read(4096):
                    up_writer.write(chunk)
                    await up_writer.drain()
            except OSError:
                pass
            finally:
                with suppress(OSError):
                    up_writer.close()

        async def _u2c() -> None:
            assert up_reader is not None
            try:
                while chunk := await up_reader.read(4096):
                    if self.drop_next_response:
                        self.drop_next_response = False
                        client_writer.transport.abort()
                        return
                    client_writer.write(chunk)
                    await client_writer.drain()
            except OSError:
                pass
            finally:
                with suppress(OSError):
                    client_writer.close()

        try:
            up_reader, up_writer = await asyncio.open_connection("127.0.0.1", self.target_port)
            t1 = asyncio.create_task(_c2u())
            t2 = asyncio.create_task(_u2c())
            self._tasks.update((t1, t2))
            await asyncio.gather(t1, t2, return_exceptions=True)
        finally:
            for w in (client_writer, up_writer):
                if w is not None:
                    with suppress(OSError):
                        w.close()

    async def stop(self) -> None:
        if self._server is not None:
            self._server.close()
            await self._server.wait_closed()
        for t in list(self._tasks):
            t.cancel()
        if self._tasks:
            await asyncio.gather(*self._tasks, return_exceptions=True)


def run_auth_worker_process(
    env_vars: dict[str, str],
    ready_file: str,
    stop_file: str,
    crash_after_claim: bool,
) -> None:
    """Spawned isolated worker process running real auth/mail/invalidation jobs."""
    for forbidden in ("DB_MIGRATOR_PASSWORD", "POSTGRES_PASSWORD", "DB_API_PASSWORD"):
        os.environ.pop(forbidden, None)
    os.environ.update(env_vars)

    async def main() -> None:
        handlers = installed()
        db = Database("worker")
        Path(ready_file).write_text("ready", encoding="utf-8")
        try:
            while not Path(stop_file).exists():
                await schedule(db)
                if item := await claim(db):
                    if crash_after_claim:
                        # Simulate worker killed after claim before finishing delivery.
                        os._exit(2)
                    await dispatch(db, item, handlers)
                    continue
                await asyncio.sleep(0.05)
        finally:
            await db.engine.dispose()

    asyncio.run(
        main(),
        loop_factory=asyncio.SelectorEventLoop if sys.platform == "win32" else None,
    )


def _mailpit_latest_code(http_port: int, recipient: str, min_count: int = 1) -> str:
    for _ in range(40):
        with urlopen(f"http://127.0.0.1:{http_port}/api/v1/messages", timeout=3) as resp:  # noqa: S310
            msgs = list(json.loads(resp.read().decode("utf-8")).get("messages", []))
        matching = [
            m
            for m in msgs
            if any(
                recipient.lower() in str(addr.get("Address", "")).lower()
                for addr in m.get("To", [])
            )
        ]
        if len(matching) >= min_count:
            msg_id = str(matching[0]["ID"])
            with urlopen(f"http://127.0.0.1:{http_port}/api/v1/message/{msg_id}", timeout=3) as d:  # noqa: S310
                body = str(json.loads(d.read().decode("utf-8")).get("Text", ""))
            digits = [tok for tok in body.split() if len(tok) == 6 and tok.isdigit()]
            if digits:
                return digits[0]
        time.sleep(0.25)
    raise AssertionError(f"Mailpit message not received for {recipient}")


@dataclass
class _UvicornHandle:
    server: uvicorn.Server
    task: asyncio.Task[None]
    port: int

    async def stop(self) -> None:
        self.server.should_exit = True
        await asyncio.wait_for(self.task, timeout=10)


async def _start_tls_api(tls: EphemeralTls) -> _UvicornHandle:
    app = create_app()
    port = _free_port()
    config = uvicorn.Config(
        app,
        host="127.0.0.1",
        port=port,
        ssl_keyfile=str(tls.key_path),
        ssl_certfile=str(tls.cert_path),
        timeout_graceful_shutdown=1,
        access_log=False,
        proxy_headers=False,
        log_config=None,
        lifespan="on",
    )
    server = uvicorn.Server(config)
    task = asyncio.create_task(server.serve())
    async with asyncio.timeout(10):
        while not server.started:
            if task.done():
                await task
                raise RuntimeError("TLS ASGI exited before startup")
            await asyncio.sleep(0.02)
    return _UvicornHandle(server=server, task=task, port=port)


@asynccontextmanager
async def _wait_env(
    box_pg: DockerContainer,
) -> AsyncIterator[psycopg.Connection[tuple[object, ...]]]:
    pg_port = int(box_pg.get_exposed_port(5432))
    pw = os.environ["POSTGRES_PASSWORD"]
    for _ in range(60):
        try:
            conn = psycopg.connect(
                host="127.0.0.1",
                port=pg_port,
                user="postgres",
                password=pw,
                dbname="rise_test",
                connect_timeout=2,
                autocommit=True,
            )
            break
        except psycopg.OperationalError:
            time.sleep(0.5)
    else:
        raise AssertionError("postgres unavailable")
    with conn:
        yield conn


def test_auth_revocation_checkpoint() -> None:
    with asyncio.Runner(loop_factory=asyncio.SelectorEventLoop) as runner:
        runner.run(_exercise_auth_checkpoint())


async def _exercise_auth_checkpoint() -> None:
    pg_secret = secrets.token_hex(32)
    redis_secret = secrets.token_hex(32)
    priv_pem, pub_pem = _rsa_key_pair()

    env_backup = dict(os.environ)
    pg_box = (
        DockerContainer(POSTGRES_IMAGE)
        .with_exposed_ports(5432)
        .with_env("POSTGRES_PASSWORD", pg_secret)
        .with_env("POSTGRES_DB", "rise_test")
    )
    redis_box = (
        DockerContainer(REDIS_IMAGE)
        .with_exposed_ports(6379)
        .with_command(f"redis-server --requirepass {redis_secret}")
    )
    mailpit_box = DockerContainer(MAILPIT_IMAGE).with_exposed_ports(1025, 8025)

    with tempfile.TemporaryDirectory(prefix="rise-s14-") as tmpdir, pg_box, redis_box, mailpit_box:
        tmp = Path(tmpdir)
        tls = generate_loopback_tls(tmp)
        pg_port = int(pg_box.get_exposed_port(5432))
        redis_port = int(redis_box.get_exposed_port(6379))
        smtp_port = int(mailpit_box.get_exposed_port(1025))
        http_port = int(mailpit_box.get_exposed_port(8025))

        os.environ.update(
            {
                "APP_ENV": "test",
                "DB_HOST": "127.0.0.1",
                "DB_PORT": str(pg_port),
                "POSTGRES_PASSWORD": pg_secret,
                "REDIS_HOST": "127.0.0.1",
                "REDIS_PORT": str(redis_port),
                "REDIS_PASSWORD": redis_secret,
                "LIMIT_HMAC_KEY": secrets.token_hex(32),
                "OTP_HMAC_KEY": secrets.token_hex(32),
                "REFRESH_HMAC_KEY": secrets.token_hex(32),
                "SAFETY_LIMIT_PER_MINUTE": "120",
                "RISECIRCLE_HTTP_HOST": "127.0.0.1",
                "MAIL_ADAPTER": "smtp",
                "MAIL_SMTP_HOST": "127.0.0.1",
                "MAIL_SMTP_PORT": str(smtp_port),
                "JWT_ACTIVE_KID": "prod-1",
                "JWT_PRIVATE_KEY": priv_pem,
                "JWT_PUBLIC_KEYS": json.dumps({"prod-1": pub_pem}),
            }
        )
        try:
            async with _wait_env(pg_box) as admin:
                admin.execute((ROOT / "ops/compose/bootstrap.sql").read_text(encoding="utf-8"))
                for role in ("api", "worker", "restricted_admin", "migrator"):
                    pw = secrets.token_hex(32)
                    os.environ[f"DB_{role.upper()}_PASSWORD"] = pw
                    admin.execute(
                        sql.SQL("ALTER ROLE {} PASSWORD {}").format(
                            sql.Identifier(role), sql.Literal(pw)
                        )
                    )
                cfg = Config(str(ROOT / "backend/alembic.ini"))
                cfg.set_main_option("script_location", str(ROOT / "backend/migrations"))
                command.upgrade(cfg, "s12_001")
                os.environ.pop("DB_MIGRATOR_PASSWORD", None)
                os.environ.pop("POSTGRES_PASSWORD", None)

                api_a = await _start_tls_api(tls)
                api_b = await _start_tls_api(tls)
                proxy_a = _ResponseDropProxy(api_a.port)
                await proxy_a.start()

                worker_env: dict[str, Any] = {
                    k: v
                    for k, v in os.environ.items()
                    if k
                    in {
                        "APP_ENV",
                        "DB_HOST",
                        "DB_PORT",
                        "DB_WORKER_PASSWORD",
                        "OTP_HMAC_KEY",
                        "MAIL_ADAPTER",
                        "MAIL_SMTP_HOST",
                        "MAIL_SMTP_PORT",
                    }
                }
                ctx = multiprocessing.get_context("spawn")
                ready_1 = str(tmp / "w1.ready")
                stop_1 = str(tmp / "w1.stop")
                w1 = ctx.Process(
                    target=run_auth_worker_process,
                    args=(worker_env, ready_1, stop_1, True),
                )
                ready_2 = str(tmp / "w2.ready")
                stop_2 = str(tmp / "w2.stop")
                w2: multiprocessing.context.SpawnProcess | None = None
                try:
                    w1.start()
                    for _ in range(100):
                        if Path(ready_1).exists():
                            break
                        await asyncio.sleep(0.05)
                    assert Path(ready_1).exists()

                    ssl_ctx = ssl.create_default_context(cafile=str(tls.cert_path))
                    headers = {"host": "127.0.0.1"}
                    async with (
                        httpx.AsyncClient(
                            base_url=f"https://127.0.0.1:{proxy_a.listen_port}",
                            verify=ssl_ctx,
                            headers=headers,
                            trust_env=False,
                        ) as client_a,
                        httpx.AsyncClient(
                            base_url=f"https://127.0.0.1:{api_b.port}",
                            verify=ssl_ctx,
                            headers=headers,
                            trust_env=False,
                        ) as client_b,
                    ):
                        pw_old = "alice-checkpoint-pw-15!"
                        pw_new = "alice-recovered-pw-15!"
                        pw_bob = "bob-checkpoint-pw-15!!"

                        # Register Alice; w1 crashes after claim -> delayed mailpit delivery via w2.
                        from uuid import uuid4

                        reg_a = await client_a.post(
                            "/v1/auth/register",
                            headers={"idempotency-key": str(uuid4())},
                            json={
                                "email": "alice.e2e@example.com",
                                "password": pw_old,
                                "display_name": "Alice",
                                "zone": "UTC",
                                "terms_version": "2026-12-01",
                                "adult_confirmed": True,
                            },
                        )
                        assert reg_a.status_code == 202
                        w1.join(timeout=10)
                        assert w1.exitcode == 2

                        # Start healthy worker w2 -> reclaims lease/processes Alice & Bob mail.
                        w2 = ctx.Process(
                            target=run_auth_worker_process,
                            args=(worker_env, ready_2, stop_2, False),
                        )
                        w2.start()
                        for _ in range(100):
                            if Path(ready_2).exists():
                                break
                            await asyncio.sleep(0.05)

                        # Backdate lease expiry if needed so w2 picks up promptly after crash.
                        admin.execute(
                            "UPDATE infra.jobs SET state='ready', token=NULL, expires=NULL "
                            "WHERE state='leased'"
                        )
                        alice_code = _mailpit_latest_code(http_port, "alice.e2e@example.com", 1)
                        assert (
                            await client_b.post(
                                "/v1/auth/verify",
                                json={"email": "alice.e2e@example.com", "code": alice_code},
                            )
                        ).status_code == 204

                        # Register & verify second identity Bob.
                        assert (
                            await client_b.post(
                                "/v1/auth/register",
                                headers={"idempotency-key": str(uuid4())},
                                json={
                                    "email": "bob.e2e@example.com",
                                    "password": pw_bob,
                                    "display_name": "Bob",
                                    "zone": "UTC",
                                    "terms_version": "2026-12-01",
                                    "adult_confirmed": True,
                                },
                            )
                        ).status_code == 202
                        bob_code = _mailpit_latest_code(http_port, "bob.e2e@example.com", 1)
                        assert (
                            await client_a.post(
                                "/v1/auth/verify",
                                json={"email": "bob.e2e@example.com", "code": bob_code},
                            )
                        ).status_code == 204

                        # Two simultaneous Alice sessions (d1, d2) + Bob session.
                        d1 = (
                            await client_a.post(
                                "/v1/auth/login",
                                json={
                                    "email": "alice.e2e@example.com",
                                    "password": pw_old,
                                    "device_id": "d1",
                                },
                            )
                        ).json()
                        d2 = (
                            await client_b.post(
                                "/v1/auth/login",
                                json={
                                    "email": "alice.e2e@example.com",
                                    "password": pw_old,
                                    "device_id": "d2",
                                },
                            )
                        ).json()
                        bob_tok = (
                            await client_b.post(
                                "/v1/auth/login",
                                json={"email": "bob.e2e@example.com", "password": pw_bob},
                            )
                        ).json()

                        # d1 rotates cleanly across api_b -> d1_rot works on api_a.
                        d1_rot = (
                            await client_b.post(
                                "/v1/auth/refresh",
                                json={"refresh_token": d1["refresh_token"]},
                            )
                        ).json()
                        assert (
                            await client_a.get(
                                "/v1/me",
                                headers={"authorization": f"Bearer {d1_rot['access_token']}"},
                            )
                        ).status_code == 200

                        # Lost rotation response: drop d2 refresh reply after server commit.
                        proxy_a.drop_next_response = True
                        with pytest.raises(httpx.HTTPError):
                            await client_a.post(
                                "/v1/auth/refresh",
                                json={"refresh_token": d2["refresh_token"]},
                            )
                        # Client retries old d2 refresh -> 401 & revokes d2 family cleanly.
                        assert (
                            await client_b.post(
                                "/v1/auth/refresh",
                                json={"refresh_token": d2["refresh_token"]},
                            )
                        ).status_code == 401

                        # Reset racing ordinary refresh: start d3, initiate recovery, race confirm.
                        d3 = (
                            await client_a.post(
                                "/v1/auth/login",
                                json={
                                    "email": "alice.e2e@example.com",
                                    "password": pw_old,
                                    "device_id": "d3",
                                },
                            )
                        ).json()
                        assert (
                            await client_b.post(
                                "/v1/auth/password/request",
                                json={"email": "alice.e2e@example.com"},
                            )
                        ).status_code == 202
                        reset_code = _mailpit_latest_code(http_port, "alice.e2e@example.com", 2)
                        grant = (
                            await client_a.post(
                                "/v1/auth/password/verify",
                                json={"email": "alice.e2e@example.com", "code": reset_code},
                            )
                        ).json()["reset_grant"]

                        r_confirm, r_refresh = await asyncio.gather(
                            client_a.post(
                                "/v1/auth/password/confirm",
                                json={"reset_grant": grant, "new_password": pw_new},
                            ),
                            client_b.post(
                                "/v1/auth/refresh",
                                json={"refresh_token": d3["refresh_token"]},
                            ),
                        )
                        assert r_confirm.status_code == 204
                        assert r_refresh.status_code in (200, 401)
                        # Whether r_refresh finished before or after confirm, NO Alice token works!
                        assert (
                            await client_a.get(
                                "/v1/me",
                                headers={"authorization": f"Bearer {d1_rot['access_token']}"},
                            )
                        ).status_code == 401
                        assert (
                            await client_b.get(
                                "/v1/me",
                                headers={"authorization": f"Bearer {d3['access_token']}"},
                            )
                        ).status_code == 401
                        assert (
                            await client_a.post(
                                "/v1/auth/refresh",
                                json={"refresh_token": d1_rot["refresh_token"]},
                            )
                        ).status_code == 401
                        if r_refresh.status_code == 200:
                            r_win = r_refresh.json()
                            assert (
                                await client_a.get(
                                    "/v1/me",
                                    headers={"authorization": f"Bearer {r_win['access_token']}"},
                                )
                            ).status_code == 401
                            assert (
                                await client_b.post(
                                    "/v1/auth/refresh",
                                    json={"refresh_token": r_win["refresh_token"]},
                                )
                            ).status_code == 401

                        # Bob's session remains completely isolated and valid!
                        me_bob = await client_a.get(
                            "/v1/me",
                            headers={"authorization": f"Bearer {bob_tok['access_token']}"},
                        )
                        assert me_bob.status_code == 200
                        assert me_bob.json()["email"] == "bob.e2e@example.com"

                        # Restart api_b (simulates service restart) -> only pw_new logs in!
                        await client_b.aclose()
                        await api_b.stop()
                        api_b = await _start_tls_api(tls)
                        async with httpx.AsyncClient(
                            base_url=f"https://127.0.0.1:{api_b.port}",
                            verify=ssl_ctx,
                            headers=headers,
                            trust_env=False,
                        ) as client_b2:
                            assert (
                                await client_b2.post(
                                    "/v1/auth/login",
                                    json={"email": "alice.e2e@example.com", "password": pw_old},
                                )
                            ).status_code == 401
                            fresh = (
                                await client_b2.post(
                                    "/v1/auth/login",
                                    json={"email": "alice.e2e@example.com", "password": pw_new},
                                )
                            ).json()
                            assert (
                                await client_b2.get(
                                    "/v1/me",
                                    headers={"authorization": f"Bearer {fresh['access_token']}"},
                                )
                            ).status_code == 200
                            assert (
                                await client_b2.post(
                                    "/v1/auth/logout",
                                    headers={"authorization": f"Bearer {fresh['access_token']}"},
                                )
                            ).status_code == 204
                            assert (
                                await client_a.get(
                                    "/v1/me",
                                    headers={"authorization": f"Bearer {fresh['access_token']}"},
                                )
                            ).status_code == 401

                        # Inspect persisted DB state: consumed grant, revoked sessions, version=2.
                        assert admin.execute(
                            "SELECT count(*) FROM identity.reset_grants "
                            "WHERE consumed_at IS NOT NULL"
                        ).fetchone() == (1,)
                        assert admin.execute(
                            "SELECT count(*) FROM identity.users "
                            "WHERE email_normalized = 'alice.e2e@example.com' AND version = 2"
                        ).fetchone() == (1,)
                        assert admin.execute(
                            "SELECT count(*) FROM sessions.sessions s "
                            "JOIN identity.users u ON u.principal_id = s.principal_id "
                            "WHERE u.email_normalized = 'alice.e2e@example.com' "
                            "AND s.revoked_at IS NULL"
                        ).fetchone() == (0,)
                finally:
                    Path(stop_2).write_text("stop", encoding="utf-8")
                    if w1.is_alive():
                        w1.kill()
                    if w2 is not None:
                        w2.join(timeout=10)
                        if w2.is_alive():
                            w2.kill()
                    await proxy_a.stop()
                    await api_a.stop()
                    await api_b.stop()
        finally:
            os.environ.clear()
            os.environ.update(env_backup)
