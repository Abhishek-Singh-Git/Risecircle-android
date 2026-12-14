"""Live PostgreSQL integration tests for S52 independent log-rule challenge evaluation."""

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
from app.domains.challenges.log_rules.service import reconcile_owner_log_attempts

ROOT = Path(__file__).resolve().parents[4]


def test_log_rules_live(monkeypatch: pytest.MonkeyPatch) -> None:
    with asyncio.Runner(loop_factory=asyncio.SelectorEventLoop) as runner:
        runner.run(_exercise_log_rules_live(monkeypatch))


async def _exercise_log_rules_live(monkeypatch: pytest.MonkeyPatch) -> None:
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

        rev_id, owner_id = uuid4(), uuid4()
        circle_id, goal_id, inst_id, log_id = uuid4(), uuid4(), uuid4(), uuid4()
        ch1_id, ch2_id = uuid4(), uuid4()
        a1_id, a2_id = uuid4(), uuid4()
        now = datetime.now(UTC)
        dl1 = now + timedelta(hours=2)
        dl2 = now + timedelta(hours=4)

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
                for uid in (rev_id, owner_id):
                    admin.execute(
                        "INSERT INTO identity.principals "
                        "(id, kind, state, created_at, activated_at) "
                        "VALUES (%s, 'user', 'active', clock_timestamp(), clock_timestamp())",
                        (uid,),
                    )
                admin.execute(
                    "INSERT INTO circles.circles "
                    "(id, name_display, name_normalized, capacity, leader_id, invite_secret_hash) "
                    "VALUES (%s, 'Log Circle', 'log circle', 6, %s, 'h')",
                    (circle_id, rev_id),
                )
                admin.execute(
                    "INSERT INTO circles.membership_periods "
                    "(id, circle_id, principal_id, role, joined_at) "
                    "VALUES (%s, %s, %s, 'leader', clock_timestamp() - interval '1 hour'), "
                    "(%s, %s, %s, 'member', clock_timestamp() - interval '1 hour')",
                    (uuid4(), circle_id, rev_id, uuid4(), circle_id, owner_id),
                )
                admin.execute("SELECT set_config('rise.actor', %s, true)", (str(owner_id),))
                admin.execute(
                    "INSERT INTO goals.goals (id, owner_id, title, unit, created_local_date) "
                    "VALUES (%s, %s, 'Run', 'minutes', %s)",
                    (goal_id, owner_id, now.date()),
                )
                admin.execute(
                    "INSERT INTO goals.goal_instances "
                    "(id, goal_id, owner_id, local_date, target_snapshot, unit_snapshot) "
                    "VALUES (%s, %s, %s, %s, 30, 'minutes')",
                    (inst_id, goal_id, owner_id, now.date()),
                )
                admin.execute(
                    "INSERT INTO activity.activity_logs "
                    "(id, owner_id, goal_id, instance_id, "
                    "client_uuid, local_date, amount, logged_at) "
                    "VALUES (%s, %s, %s, %s, %s, %s, 30, %s)",
                    (
                        log_id,
                        owner_id,
                        goal_id,
                        inst_id,
                        uuid4(),
                        now.date(),
                        now + timedelta(minutes=10),
                    ),
                )
                admin.execute("SELECT set_config('rise.scope', 'worker:challenges', true)")
                for ch_id, aid, dl in ((ch1_id, a1_id, dl1), (ch2_id, a2_id, dl2)):
                    admin.execute(
                        "INSERT INTO challenges.challenges "
                        "(id, circle_id, creator_id, conditions, deadline, mode, log_rule) "
                        "VALUES (%s, %s, %s, 'Run 30 min', %s, 'log_rule', "
                        '\'{"required_unit": "minutes", "target_amount": 30}\'::jsonb)',
                        (ch_id, circle_id, rev_id, dl),
                    )
                    admin.execute(
                        "INSERT INTO challenges.challenge_attempts "
                        "(id, challenge_id, circle_id, participant_id, reviewer_id, "
                        "mode, state, version, bound_goal_id, deadline, decided_at) "
                        "VALUES (%s, %s, %s, %s, %s, 'log_rule', 'accepted', 2, %s, %s, %s)",
                        (aid, ch_id, circle_id, owner_id, rev_id, goal_id, dl, now),
                    )

        worker_db = Database("worker")
        try:
            # 1. Earliest deadline (a1) consumes the single log; a2 cannot reuse it and fails
            outcomes = await reconcile_owner_log_attempts(worker_db, owner_id=owner_id, as_of=dl2)
            assert outcomes == ["passed", "failed"]

            # 2. Delete the log as owner -> compensating re-evaluation flips a1 to failed
            with (
                psycopg.connect(
                    host="127.0.0.1",
                    port=pg_port,
                    dbname="rise_test",
                    user="postgres",
                    password=secret,
                ) as upd,
                upd.transaction(),
            ):
                upd.execute("SET LOCAL ROLE rise_owner")
                upd.execute("SELECT set_config('rise.actor', %s, true)", (str(owner_id),))
                upd.execute(
                    "UPDATE activity.activity_logs SET deleted_at = %s WHERE id = %s",
                    (dl2 + timedelta(minutes=5), log_id),
                )

            outcomes_after = await reconcile_owner_log_attempts(
                worker_db, owner_id=owner_id, as_of=dl2 + timedelta(minutes=5)
            )
            assert outcomes_after == ["failed", "failed"]
            async with worker_db.transaction() as session:
                await session.execute(
                    text("SELECT set_config('rise.scope', 'worker:challenges', true)")
                )
                res_row = (
                    await session.execute(
                        text(
                            "SELECT outcome, revision FROM challenges.attempt_results "
                            "WHERE attempt_id = :aid"
                        ),
                        {"aid": a1_id},
                    )
                ).one()
                assert res_row.outcome == "failed"
                assert int(res_row.revision) == 2
        finally:
            await worker_db.engine.dispose()
