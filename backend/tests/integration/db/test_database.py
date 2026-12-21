import asyncio
import secrets
import time
from pathlib import Path

import psycopg
import pytest
from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from httpx import ASGITransport, AsyncClient
from psycopg import sql
from sqlalchemy import create_engine, text
from sqlalchemy.exc import ProgrammingError, TimeoutError
from testcontainers.core.container import DockerContainer

from app.core.db.runtime import Database, database_url
from app.main import create_internal_app

ROOT = Path(__file__).resolve().parents[4]


def test_real_database(monkeypatch: pytest.MonkeyPatch) -> None:
    with asyncio.Runner(loop_factory=asyncio.SelectorEventLoop) as runner:
        runner.run(exercise_database(monkeypatch))


async def exercise_database(monkeypatch: pytest.MonkeyPatch) -> None:
    secret = secrets.token_hex(32)
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("DB_HOST", "127.0.0.1")
    box = DockerContainer("postgres:17.6-bookworm").with_exposed_ports(5432)
    box.with_env("POSTGRES_PASSWORD", secret).with_env("POSTGRES_DB", "rise_test")
    with box:
        port = int(box.get_exposed_port(5432))
        monkeypatch.setenv("DB_PORT", str(port))
        for _ in range(60):
            try:
                admin = psycopg.connect(
                    host="127.0.0.1",
                    port=port,
                    user="postgres",
                    password=secret,
                    dbname="rise_test",
                    connect_timeout=2,
                    autocommit=True,
                )
                break
            except psycopg.OperationalError:
                time.sleep(0.5)
        else:
            pytest.fail("database unavailable")
        with admin:
            admin.execute((ROOT / "ops/compose/bootstrap.sql").read_text())
            for role in ("api", "worker", "restricted_admin", "migrator"):
                password = secrets.token_hex(32)
                monkeypatch.setenv("DB_" + role.upper() + "_PASSWORD", password)
                admin.execute(
                    sql.SQL("ALTER ROLE {} PASSWORD {}").format(
                        sql.Identifier(role), sql.Literal(password)
                    )
                )
            cfg = Config("alembic.ini")
            assert ScriptDirectory.from_config(cfg).get_heads() == ["s66_001"]
            command.upgrade(cfg, "head")
            command.check(cfg)
            with admin.transaction():
                admin.execute("SELECT pg_advisory_xact_lock(740004)")
                with pytest.raises(RuntimeError, match="migration busy"):
                    command.upgrade(cfg, "head")
            command.downgrade(cfg, "base")
            command.upgrade(cfg, "s05_001")
            admin.execute("CREATE TABLE public.sentinel(id integer PRIMARY KEY)")
            admin.execute("INSERT INTO public.sentinel VALUES(1)")
            command.upgrade(cfg, "s06_001")
            assert admin.execute("SELECT id FROM public.sentinel").fetchone() == (1,)
            admin.execute("""INSERT INTO infra.outbox_events VALUES
                (gen_random_uuid(),gen_random_uuid(),1,'probe',gen_random_uuid(),1,now())""")
            command.upgrade(cfg, "head")
            command.downgrade(cfg, "s06_001")
            command.upgrade(cfg, "head")
            assert admin.execute("SELECT count(*) FROM infra.outbox_events").fetchone() == (1,)
            admin.execute("DELETE FROM infra.outbox_events WHERE kind='probe'")
            assert admin.execute("SELECT id FROM public.sentinel").fetchone() == (1,)
            admin.execute("DROP TABLE public.sentinel")
            command.check(cfg)
            for role_name in ("api", "worker", "restricted_admin"):
                engine = create_engine(database_url(role_name))
                with engine.connect() as conn:
                    assert conn.scalar(
                        text(
                            "SELECT NOT (rolsuper OR rolbypassrls) "
                            "FROM pg_roles WHERE rolname=current_user"
                        )
                    )
                    with pytest.raises(ProgrammingError) as failure:
                        conn.execute(text("CREATE TABLE infra.forbidden(i int)"))
                    assert getattr(failure.value.orig, "sqlstate", None) == "42501"
                engine.dispose()
            from tests.security.isolation import exercise

            await exercise(admin)
            admin.execute("CREATE TABLE public.scratch(i int)")
            admin.execute("GRANT INSERT ON public.scratch TO api")
            monkeypatch.delenv("DB_MIGRATOR_PASSWORD")
            from tests.jobs.delivery import exercise_queue

            await exercise_queue(admin)
            await exercise_pool()
            from tests.integration.limits.safety import exercise_safety

            await exercise_safety(admin, monkeypatch)
            assert admin.execute("SELECT count(*) FROM public.scratch").fetchone() == (0,)
        app = create_internal_app()
        async with (
            app.router.lifespan_context(app),
            AsyncClient(transport=ASGITransport(app=app), base_url="http://localhost") as client,
        ):
            assert (await client.get("/internal/ready")).status_code == 200
            box.get_wrapped_container().stop(timeout=1)
            response = await client.get("/internal/ready")
            assert response.status_code == 503 and response.json() == {"status": "unavailable"}


async def exercise_pool() -> None:
    db = Database()
    try:

        async def hold(started: asyncio.Event) -> None:
            async with db.transaction() as session:
                await session.execute(text("INSERT INTO public.scratch VALUES(:n)"), {"n": 1})
                started.set()
                await asyncio.Event().wait()

        from sqlalchemy.exc import DBAPIError
        from sqlalchemy.ext.asyncio import AsyncSession

        attempts = 0

        async def retry(session: AsyncSession) -> int:
            nonlocal attempts
            attempts += 1
            if attempts == 1:
                await session.execute(text("DO $$ BEGIN RAISE serialization_failure; END $$"))
            return attempts

        with pytest.raises(DBAPIError):
            await db.run(retry)
        assert attempts == 1
        attempts = 0
        assert await db.run(retry, idempotent=True) == 2

        events = [asyncio.Event() for _ in range(5)]
        tasks = [asyncio.create_task(hold(e)) for e in events]
        try:
            await asyncio.wait_for(asyncio.gather(*(e.wait() for e in events)), 10)
            assert db.metrics()["in_use"] == 5
            with pytest.raises(TimeoutError):
                async with db.transaction() as session:
                    await session.execute(text("SELECT 1"))
        finally:
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
        with pytest.raises(ValueError):
            async with db.transaction() as session:
                await session.execute(text("INSERT INTO public.scratch VALUES(2)"))
                raise ValueError
        assert db.metrics()["in_use"] == 0 and await db.ready()
    finally:
        await db.engine.dispose()
