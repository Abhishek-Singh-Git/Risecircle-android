"""Live PostgreSQL + CI metadata inventory tests for S63 retention enforcement."""

from __future__ import annotations

import asyncio
import importlib
import pkgutil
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
from sqlalchemy import MetaData, text
from testcontainers.core.container import DockerContainer

import app.core as core_pkg
import app.domains as domains_pkg
from app.core.db.runtime import Database
from app.core.lifecycle.inventory import assert_inventory_covers_metadata
from app.core.lifecycle.retention import run_retention_sweep

ROOT = Path(__file__).resolve().parents[4]


def test_retention_inventory_covers_all_tables() -> None:
    metadata = MetaData()
    for pkg in (domains_pkg, core_pkg):
        for mod in pkgutil.walk_packages(pkg.__path__, pkg.__name__ + "."):
            if mod.name.endswith(".schema_v1"):
                module = importlib.import_module(mod.name)
                if hasattr(module, "tables"):
                    module.tables(metadata)
    assert_inventory_covers_metadata(metadata)


def test_retention_sweep_live(monkeypatch: pytest.MonkeyPatch) -> None:
    with asyncio.Runner(loop_factory=asyncio.SelectorEventLoop) as runner:
        runner.run(_exercise_retention_live(monkeypatch))


async def _exercise_retention_live(monkeypatch: pytest.MonkeyPatch) -> None:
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

        now = datetime.now(UTC)
        old_30h = now - timedelta(hours=30)
        old_200d = now - timedelta(days=200)
        pending_id, active_id, rev_id = uuid4(), uuid4(), uuid4()
        circle_id = uuid4()
        ch_closed, ch_disputed = uuid4(), uuid4()
        att_disputed, disp_id = uuid4(), uuid4()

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
                admin.execute(
                    "INSERT INTO identity.principals (id, kind, state, created_at, expires_at) "
                    "VALUES (%s, 'user', 'pending', %s, %s)",
                    (pending_id, old_30h, old_30h + timedelta(hours=24)),
                )
                admin.execute(
                    "INSERT INTO identity.principals (id, kind, state, created_at, activated_at) "
                    "VALUES (%s, 'user', 'active', %s, %s), (%s, 'user', 'active', %s, %s)",
                    (active_id, old_200d, old_200d, rev_id, old_200d, old_200d),
                )
                admin.execute(
                    "INSERT INTO circles.circles "
                    "(id, name_display, name_normalized, capacity, leader_id, invite_secret_hash) "
                    "VALUES (%s, 'Retention Circle', 'retention circle', 6, %s, 'h')",
                    (circle_id, active_id),
                )
                admin.execute(
                    "INSERT INTO circles.membership_periods "
                    "(id, circle_id, principal_id, role, joined_at) "
                    "VALUES (%s, %s, %s, 'leader', %s), (%s, %s, %s, 'member', %s)",
                    (uuid4(), circle_id, active_id, old_200d, uuid4(), circle_id, rev_id, old_200d),
                )
                admin.execute("SELECT set_config('rise.scope', 'worker:competition', true)")
                admin.execute(
                    "INSERT INTO competition.xp_balances "
                    "(principal_id, xp_total, verified_win_count) VALUES (%s, 150, 15)",
                    (active_id,),
                )
                admin.execute(
                    "INSERT INTO competition.badge_grants "
                    "(id, principal_id, badge_code, granted_at) "
                    "VALUES (%s, %s, 'tenth_verified_win', %s)",
                    (uuid4(), active_id, old_200d),
                )
                admin.execute("SELECT set_config('rise.scope', 'worker:challenges', true)")
                admin.execute(
                    "INSERT INTO challenges.challenges "
                    "(id, circle_id, creator_id, conditions, deadline, mode, created_at) "
                    "VALUES (%s, %s, %s, 'Old closed', %s, 'manual_proof', %s), "
                    "       (%s, %s, %s, 'Old disputed', %s, 'manual_proof', %s)",
                    (
                        ch_closed,
                        circle_id,
                        active_id,
                        old_200d + timedelta(days=1),
                        old_200d,
                        ch_disputed,
                        circle_id,
                        active_id,
                        old_200d + timedelta(days=1),
                        old_200d,
                    ),
                )
                admin.execute(
                    "INSERT INTO challenges.challenge_attempts "
                    "(id, challenge_id, circle_id, participant_id, reviewer_id, "
                    " mode, state, version, deadline, settled_at) "
                    "VALUES (%s, %s, %s, %s, %s, 'manual_proof', 'failed', 4, %s, %s)",
                    (
                        att_disputed,
                        ch_disputed,
                        circle_id,
                        active_id,
                        rev_id,
                        old_200d + timedelta(days=1),
                        old_200d,
                    ),
                )
                admin.execute("SELECT set_config('rise.scope', 'worker:disputes', true)")
                admin.execute(
                    "INSERT INTO disputes.disputes "
                    "(id, attempt_id, opened_by, participant_id, reviewer_id, initial_outcome, "
                    " status, opened_at, statement_due_at, review_target_at) "
                    "VALUES (%s, %s, %s, %s, %s, 'failed', 'open', %s, %s, %s)",
                    (
                        disp_id,
                        att_disputed,
                        active_id,
                        active_id,
                        rev_id,
                        old_200d,
                        now + timedelta(hours=12),
                        now + timedelta(hours=48),
                    ),
                )

        worker_db = Database("worker")
        try:
            async with worker_db.transaction() as session:
                c1 = await run_retention_sweep(session, now=now)
                assert c1["identity.principals"] == 1
                assert c1["challenges.challenges"] == 1  # only ch_closed; ch_disputed kept!

                # Idempotent second run
                c2 = await run_retention_sweep(session, now=now)
                assert c2["identity.principals"] == 0
                assert c2["challenges.challenges"] == 0

                # XP & badges survive normal history expiry per D21
                xp = (
                    await session.execute(
                        text(
                            "SELECT xp_total FROM competition.xp_balances WHERE principal_id = :pid"
                        ),
                        {"pid": active_id},
                    )
                ).scalar_one()
                assert xp == 150
        finally:
            await worker_db.engine.dispose()
