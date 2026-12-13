import asyncio
import secrets
from uuid import uuid4

import psycopg
import pytest
from sqlalchemy import text
from sqlalchemy.exc import ProgrammingError

from app.core.db.runtime import Database
from app.core.limits.service import Admission, Dimensions, RateLimited, Withdrawal, cleanup
from app.core.security.context import Actor, scoped
from tests.integration.limits.harness import configure, denial, replica, server


async def exercise_safety(
    admin: psycopg.Connection[tuple[object, ...]], mp: pytest.MonkeyPatch
) -> None:
    configure(mp)
    owner = Actor(uuid4())
    other = Actor(uuid4())
    role_checks(admin)
    admin.execute("CREATE TABLE public.withdraw_test(subject uuid PRIMARY KEY, active boolean)")
    admin.execute("INSERT INTO public.withdraw_test VALUES(%s,true)", (owner.subject,))
    admin.execute("GRANT SELECT,UPDATE ON public.withdraw_test TO api")
    async with (
        server(mp) as box,
        replica(owner, owner) as (one, first),
        replica(owner, owner) as (two, second),
        replica(None, owner) as (anonymous, _),
        replica(other, owner) as (wrong, _),
    ):
        assert (await one.post("/v1/write")).status_code == 200
        box.get_wrapped_container().stop(timeout=1)
        denial(await one.post("/v1/write"), 503)
        path = "/v1/safety.revoke"
        denial(await anonymous.post(path, headers={"x-actor": str(owner.subject)}), 401)
        denial(await wrong.post(path, headers={"x-actor": str(owner.subject)}), 404)
        assert admin.execute("SELECT active FROM public.withdraw_test").fetchone() == (True,)
        assert (await one.post(path)).status_code == 200
        assert admin.execute("SELECT active FROM public.withdraw_test").fetchone() == (False,)
        assert admin.execute("SELECT count(*) FROM infra.safety_limit_buckets").fetchone() == (2,)
        # With a configured capacity of two, only one remaining slot can be won.
        replies = await asyncio.gather(one.post(path), two.post(path))
        assert sorted(r.status_code for r in replies) == [200, 429]
        denial(next(r for r in replies if r.status_code == 429), 429)
        with pytest.raises(RateLimited):
            await first.limit(Withdrawal.REVOKE, Dimensions(owner))
        for action in (Withdrawal.EXIT, Withdrawal.DELETE):
            assert (await two.post("/v1/" + action.value)).status_code == 200
        admin.execute("UPDATE infra.safety_limit_buckets SET expires_at=now()-interval '1 second'")
        await second.limit(Withdrawal.REVOKE, Dimensions(owner))
        worker = Database("worker")
        try:
            await cleanup(worker)
        finally:
            await worker.engine.dispose()
        assert admin.execute(
            "SELECT hits,octet_length(bucket) FROM infra.safety_limit_buckets"
        ).fetchall() == [(1, 32)]
        # Fill the remaining slot, then prove this exact request waits across expiry.
        await first.limit(Withdrawal.REVOKE, Dimensions(owner))
        await wait_across_expiry(admin, first, owner)
        # A lock on the safety path must time out, never admit or leak a transaction.
        with admin.transaction():
            admin.execute("SELECT * FROM infra.safety_limit_buckets FOR UPDATE")
            async with asyncio.timeout(6):
                denial(await one.post(path), 503)
        assert (await one.post(path)).status_code == 200
        assert first.database.metrics()["in_use"] == 0
        with pytest.raises(ProgrammingError) as denied:
            async with scoped(
                first.database, owner, Withdrawal.EXIT.value, owner.subject
            ) as session:
                await session.execute(
                    text("SELECT infra.take_safety(:subject,:token,2)"),
                    {"subject": other.subject, "token": secrets.token_bytes(32)},
                )
        assert getattr(denied.value.orig, "sqlstate", None) == "42501"
    admin.execute("DROP TABLE public.withdraw_test")


async def wait_across_expiry(
    admin: psycopg.Connection[tuple[object, ...]], admission: Admission, owner: Actor
) -> None:
    async with asyncio.TaskGroup() as tasks:
        with admin.transaction():
            admin.execute("""
                UPDATE infra.safety_limit_buckets
                SET expires_at=clock_timestamp()+interval '350 milliseconds'
                WHERE hits=2
            """)
            waiting = tasks.create_task(admission.limit(Withdrawal.REVOKE, Dimensions(owner)))
            # Observe a real blocked backend before expiry. Clear cached statistics each poll.
            async with asyncio.timeout(2):
                while True:
                    await asyncio.sleep(0.01)
                    admin.execute("SELECT pg_stat_clear_snapshot()")
                    row = admin.execute("""
                        SELECT clock_timestamp()<expires_at, EXISTS (
                            SELECT FROM pg_stat_activity
                            WHERE usename='api' AND pg_backend_pid()=ANY(pg_blocking_pids(pid))
                        ) FROM infra.safety_limit_buckets
                    """).fetchone()
                    assert row and row[0], "did not observe the lock wait before expiry"
                    if row[1]:
                        break
                while admin.execute("""
                    SELECT clock_timestamp()<expires_at FROM infra.safety_limit_buckets
                """).fetchone() == (True,):
                    await asyncio.sleep(0.01)
                assert not waiting.done()
        await waiting
    assert admin.execute("""
        SELECT hits,expires_at>clock_timestamp() FROM infra.safety_limit_buckets
    """).fetchall() == [(1, True)]


def role_checks(admin: psycopg.Connection[tuple[object, ...]]) -> None:
    assert admin.execute("""
        SELECT relrowsecurity,relforcerowsecurity FROM pg_class
        WHERE oid='infra.safety_limit_buckets'::regclass""").fetchone() == (True, True)
    for role in ("api", "worker", "restricted_admin"):
        assert admin.execute(
            """
            SELECT has_table_privilege(%s,'infra.safety_limit_buckets',
                                       'SELECT,INSERT,UPDATE,DELETE'),
              has_function_privilege(%s,'infra.take_safety(uuid,bytea,integer)','EXECUTE'),
              has_function_privilege(%s,'infra.expire_safety()','EXECUTE')
        """,
            (role, role, role),
        ).fetchone() == (False, role == "api", role == "worker")
    with pytest.raises(psycopg.errors.InsufficientPrivilege), admin.transaction():
        admin.execute("SET LOCAL ROLE api")
        admin.execute(
            "SELECT infra.take_safety(gen_random_uuid(),%s,2)", (secrets.token_bytes(32),)
        )
