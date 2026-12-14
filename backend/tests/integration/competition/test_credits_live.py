"""Live PostgreSQL tests for S56 best-three wins, displacement, compensation, and XP/badges."""

from __future__ import annotations

import asyncio
import secrets
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import psycopg
import pytest
from alembic import command
from alembic.config import Config
from psycopg import sql
from sqlalchemy import text
from testcontainers.core.container import DockerContainer

from app.core.db.runtime import Database
from app.domains.challenges.hooks.service import on_challenge_result_changed

ROOT = Path(__file__).resolve().parents[4]


def test_credits_best_three_and_compensation_live(monkeypatch: pytest.MonkeyPatch) -> None:
    with asyncio.Runner(loop_factory=asyncio.SelectorEventLoop) as runner:
        runner.run(_exercise_credits_live(monkeypatch))


async def _exercise_credits_live(monkeypatch: pytest.MonkeyPatch) -> None:
    secret = secrets.token_hex(32)
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("APP_SECRET", secrets.token_hex(32))
    monkeypatch.setenv("DB_HOST", "127.0.0.1")

    pg_box = DockerContainer("postgres:17.6-bookworm").with_exposed_ports(5432)
    pg_box.with_env("POSTGRES_PASSWORD", secret).with_env("POSTGRES_DB", "rise_test")

    with pg_box:
        pg_port = int(pg_box.get_exposed_port(5432))
        monkeypatch.setenv("DB_PORT", str(pg_port))

        for _ in range(60):
            try:
                admin = psycopg.connect(
                    host="127.0.0.1",
                    port=pg_port,
                    dbname="rise_test",
                    user="postgres",
                    password=secret,
                    autocommit=True,
                )
                break
            except psycopg.OperationalError:
                time.sleep(0.25)
        else:
            raise AssertionError("postgres unreachable")

        rev_id, p1_id = uuid4(), uuid4()
        circle_id = uuid4()
        ch_ids = [uuid4() for _ in range(4)]
        att_ids = [uuid4() for _ in range(4)]
        now = datetime.now(UTC)
        q_date = now.date()

        with admin:
            admin.execute((ROOT / "ops/compose/bootstrap.sql").read_text())
            for role in ("api", "worker", "restricted_admin", "migrator"):
                pw = secrets.token_hex(32)
                monkeypatch.setenv("DB_" + role.upper() + "_PASSWORD", pw)
                admin.execute(
                    sql.SQL("ALTER ROLE {} PASSWORD {}").format(
                        sql.Identifier(role), sql.Literal(pw)
                    )
                )

            cfg = Config(str(ROOT / "backend/alembic.ini"))
            cfg.set_main_option("script_location", str(ROOT / "backend/migrations"))
            command.upgrade(cfg, "head")
            command.check(cfg)
            monkeypatch.delenv("DB_MIGRATOR_PASSWORD", raising=False)

            with admin.transaction():
                admin.execute("SET LOCAL ROLE rise_owner")
                for uid in (rev_id, p1_id):
                    admin.execute(
                        "INSERT INTO identity.principals "
                        "(id, kind, state, created_at, activated_at) "
                        "VALUES (%s, 'user', 'active', clock_timestamp(), clock_timestamp())",
                        (uid,),
                    )
                admin.execute(
                    "INSERT INTO circles.circles "
                    "(id, name_display, name_normalized, capacity, leader_id, invite_secret_hash) "
                    "VALUES (%s, 'Credit Circle', 'credit circle', 6, %s, 'h')",
                    (circle_id, rev_id),
                )
                admin.execute(
                    "INSERT INTO circles.membership_periods "
                    "(id, circle_id, principal_id, role, joined_at) "
                    "VALUES (%s, %s, %s, 'leader', clock_timestamp() - interval '1 hour'), "
                    "(%s, %s, %s, 'member', clock_timestamp() - interval '1 hour')",
                    (uuid4(), circle_id, rev_id, uuid4(), circle_id, p1_id),
                )
                admin.execute("SELECT set_config('rise.scope', 'worker:challenges', true)")
                # First 3 passes: 10 (passed), 5 (unreviewed_pass), 5 (unreviewed_pass) -> 20
                for idx, (ch_id, aid, out) in enumerate(
                    zip(
                        ch_ids[:3],
                        att_ids[:3],
                        ("passed", "unreviewed_pass", "unreviewed_pass"),
                        strict=True,
                    )
                ):
                    admin.execute(
                        "INSERT INTO challenges.challenges "
                        "(id, circle_id, creator_id, conditions, deadline, mode) "
                        "VALUES (%s, %s, %s, %s, %s, 'manual_proof')",
                        (ch_id, circle_id, rev_id, f"Win {idx}", now + timedelta(days=1)),
                    )
                    admin.execute(
                        "INSERT INTO challenges.challenge_attempts "
                        "(id, challenge_id, circle_id, participant_id, reviewer_id, "
                        "mode, state, version, deadline, settled_at) "
                        "VALUES (%s, %s, %s, %s, %s, 'manual_proof', %s, 4, %s, %s)",
                        (aid, ch_id, circle_id, p1_id, rev_id, out, now + timedelta(days=1), now),
                    )
                    admin.execute(
                        "INSERT INTO challenges.attempt_results "
                        "(attempt_id, outcome, reason, source, "
                        "revision, qualification_date, resolved_at) "
                        "VALUES (%s, %s, 'test', 'human_review', 1, %s, %s)",
                        (aid, out, q_date, now + timedelta(seconds=idx)),
                    )

        worker_db = Database("worker")
        try:
            # 1. Reconcile 10 + 5 + 5 = 20
            async with worker_db.transaction() as session:
                r1 = await on_challenge_result_changed(
                    session,
                    member_id=p1_id,
                    circle_id=circle_id,
                    local_date=q_date,
                    cause_id=uuid4(),
                )
            assert r1.win_points == 20
            assert r1.xp_total == 20
            assert r1.verified_win_count == 1

            # 2. Verified 4th pass (10) displaces one unreviewed 5 -> 10 + 10 + 5 = 25
            async with worker_db.transaction() as session:
                await session.execute(
                    text("SELECT set_config('rise.scope', 'worker:challenges', true)")
                )
                await session.execute(
                    text(
                        "INSERT INTO challenges.challenges "
                        "(id, circle_id, creator_id, conditions, deadline, mode) "
                        "VALUES (:cid, :cir, :rev, 'Win 4', :dl, 'manual_proof')"
                    ),
                    {
                        "cid": ch_ids[3],
                        "cir": circle_id,
                        "rev": rev_id,
                        "dl": now + timedelta(days=1),
                    },
                )
                await session.execute(
                    text(
                        "INSERT INTO challenges.challenge_attempts "
                        "(id, challenge_id, circle_id, participant_id, reviewer_id, "
                        "mode, state, version, deadline, settled_at) "
                        "VALUES (:aid, :cid, :cir, :p1, :rev, "
                        "'manual_proof', 'passed', 4, :dl, :now)"
                    ),
                    {
                        "aid": att_ids[3],
                        "cid": ch_ids[3],
                        "cir": circle_id,
                        "p1": p1_id,
                        "rev": rev_id,
                        "dl": now + timedelta(days=1),
                        "now": now,
                    },
                )
                await session.execute(
                    text(
                        "INSERT INTO challenges.attempt_results "
                        "(attempt_id, outcome, reason, source, "
                        "revision, qualification_date, resolved_at) "
                        "VALUES (:aid, 'passed', 'test', 'human_review', 1, :qd, :ts)"
                    ),
                    {"aid": att_ids[3], "qd": q_date, "ts": now + timedelta(seconds=10)},
                )
                r2 = await on_challenge_result_changed(
                    session,
                    member_id=p1_id,
                    circle_id=circle_id,
                    local_date=q_date,
                    cause_id=uuid4(),
                )
            assert r2.win_points == 25
            assert r2.xp_delta == 5
            assert r2.xp_total == 25
            assert r2.verified_win_count == 2

            # 3. Reverse the 4th pass -> restores displaced 5 -> 10 + 5 + 5 = 20 (negative delta -5)
            async with worker_db.transaction() as session:
                await session.execute(
                    text("SELECT set_config('rise.scope', 'worker:challenges', true)")
                )
                await session.execute(
                    text(
                        "UPDATE challenges.attempt_results "
                        "SET outcome = 'failed' WHERE attempt_id = :aid"
                    ),
                    {"aid": att_ids[3]},
                )
                r3 = await on_challenge_result_changed(
                    session,
                    member_id=p1_id,
                    circle_id=circle_id,
                    local_date=q_date,
                    cause_id=uuid4(),
                )
            assert r3.win_points == 20
            assert r3.xp_delta == -5
            assert r3.xp_total == 20
            assert r3.verified_win_count == 1
        finally:
            await worker_db.engine.dispose()
