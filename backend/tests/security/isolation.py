"""Runs inside the registered disposable PostgreSQL suite."""

import asyncio
import secrets
from uuid import UUID, uuid4

import psycopg
import pytest
from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError, ProgrammingError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db.runtime import Database
from app.core.http.wire import PageRequest
from app.core.idempotency.guard import mutate
from app.core.security.context import Actor, scoped


def catalog(admin: psycopg.Connection[tuple[object, ...]]) -> None:
    rows = admin.execute("""
      SELECT relname,relrowsecurity,relforcerowsecurity FROM pg_class
      WHERE relnamespace='infra'::regnamespace AND relkind='r'
    """).fetchall()
    assert {"audit_events", "mutation_keys"} <= {
        name for name, enabled, forced in rows if enabled and forced
    }
    assert all(enabled and forced for _, enabled, forced in rows)
    policies = admin.execute("""
      SELECT policyname,qual,with_check FROM pg_policies
      WHERE schemaname='infra' AND tablename IN ('audit_events','mutation_keys')
    """).fetchall()
    assert {p[0] for p in policies} == {
        "queue_audit",
        "keys_scope",
        "events_scope",
        "reader",
        "retention",
        "expired",
    }
    for name, read, write in policies:
        if name in ("keys_scope", "events_scope"):
            for setting in ("rise.actor", "rise.operation", "rise.scope"):
                assert setting in str(read) and setting in str(write)


async def exercise(admin: psycopg.Connection[tuple[object, ...]]) -> None:
    catalog(admin)
    with admin.transaction(force_rollback=True):
        admin.execute("ALTER TABLE infra.audit_events NO FORCE ROW LEVEL SECURITY")
        with pytest.raises(AssertionError):
            catalog(admin)
    admin.execute(
        "CREATE TABLE public.effects(id uuid PRIMARY KEY, parent uuid "
        "REFERENCES public.effects(id) DEFERRABLE INITIALLY DEFERRED)"
    )
    admin.execute("GRANT INSERT ON public.effects TO api")
    db = Database()
    actor, other = Actor(uuid4()), Actor(uuid4())
    scope, key = uuid4(), uuid4()
    secret = secrets.token_bytes(32)
    permitted = True
    invalid = False

    async def allowed(session: AsyncSession, ref: UUID | None) -> bool:
        return permitted

    async def apply(session: AsyncSession) -> UUID:
        ref = uuid4()
        await session.execute(
            text("INSERT INTO public.effects VALUES(:id,:parent)"),
            {"id": ref, "parent": uuid4() if invalid else None},
        )
        return ref

    async def invoke(who: Actor = actor, limit: int = 1, k: UUID = key) -> UUID:
        return await mutate(
            db,
            who,
            "test.apply",
            scope,
            k,
            PageRequest(limit=limit, cursor="private-canary"),
            secret,
            allowed,
            apply,
        )

    try:
        with pytest.raises(HTTPException):
            async with scoped(db, None, "test.apply", scope):
                pytest.fail("missing actor")
        invalid = True
        with pytest.raises(IntegrityError):
            await invoke()
        invalid = False
        for query in (
            "SELECT count(*) FROM infra.mutation_keys",
            "SELECT count(*) FROM infra.audit_events",
        ):
            assert admin.execute(query).fetchone() == (0,)
        first, second = await asyncio.gather(invoke(), invoke())
        assert first == second and admin.execute(
            "SELECT count(*) FROM public.effects"
        ).fetchone() == (1,)
        with pytest.raises(HTTPException) as changed:
            await invoke(limit=2)
        assert changed.value.status_code == 409
        permitted = False
        with pytest.raises(HTTPException) as revoked:
            await invoke()
        assert revoked.value.status_code == 404
        permitted = True
        await db.engine.dispose()
        async with scoped(db, actor, "test.apply", scope) as session:
            pid = await session.scalar(text("SELECT pg_backend_pid()"))
            assert await session.scalar(text("SELECT count(*) FROM infra.mutation_keys")) == 1
        async with db.transaction() as session:
            assert pid == await session.scalar(text("SELECT pg_backend_pid()"))
            assert await session.scalar(text("SELECT count(*) FROM infra.mutation_keys")) == 0
        async with scoped(db, other, "test.apply", scope) as session:
            assert await session.scalar(text("SELECT count(*) FROM infra.audit_events")) == 0
        assert await invoke(other) != first
        assert "private-canary" not in str(
            admin.execute("SELECT * FROM infra.audit_events").fetchall()
        )
    finally:
        await db.engine.dispose()

    for role in ("api", "worker", "restricted_admin"):
        runtime = Database(role)
        try:
            if role != "restricted_admin":
                async with runtime.transaction() as session:
                    assert (
                        await session.scalar(text("SELECT count(*) FROM infra.mutation_keys")) == 0
                    )
                for op, area in (("test.other", scope), ("test.apply", uuid4())):
                    async with scoped(runtime, actor, op, area) as session:
                        assert (
                            await session.scalar(text("SELECT count(*) FROM infra.mutation_keys"))
                            == 0
                        )
            async with runtime.transaction() as session:
                assert await session.scalar(text("SELECT count(*) FROM infra.audit_events")) == 0
            async with scoped(
                runtime, actor, "audit.read" if role == "restricted_admin" else "test.apply", scope
            ) as session:
                assert await session.scalar(text("SELECT count(*) FROM infra.audit_events")) == (
                    5 if role == "restricted_admin" else 4
                )
            for stmt in (
                "DELETE FROM infra.audit_events",
                "UPDATE infra.audit_events SET outcome='applied'",
                "INSERT INTO infra.audit_events(id,actor_id,operation,scope,outcome) "
                "VALUES(gen_random_uuid(),gen_random_uuid(),'test.apply',gen_random_uuid(),'applied')",
            ):
                with pytest.raises(ProgrammingError) as failure:
                    async with scoped(runtime, actor, "test.apply", scope) as session:
                        await session.execute(text(stmt))
                assert getattr(failure.value.orig, "sqlstate", None) == "42501"
        finally:
            await runtime.engine.dispose()
    with admin.transaction():
        admin.execute("SET LOCAL ROLE rise_owner")
        assert admin.execute("SELECT count(*) FROM infra.audit_events").fetchone() == (0,)
    with admin.transaction():
        admin.execute("SET LOCAL ROLE rise_purge")
        assert admin.execute("DELETE FROM infra.mutation_keys").rowcount == 0
        assert admin.execute("DELETE FROM infra.audit_events").rowcount == 0
    admin.execute("DROP TABLE public.effects")
