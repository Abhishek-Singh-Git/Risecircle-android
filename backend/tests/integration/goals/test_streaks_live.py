"""Live PostgreSQL + Redis + FastAPI integration tests for S30 streaks & history."""

from __future__ import annotations

import asyncio
import json
import secrets
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import UUID, uuid4

import psycopg
import pytest
from alembic import command
from alembic.config import Config
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from httpx import ASGITransport, AsyncClient
from psycopg import sql
from testcontainers.core.container import DockerContainer

from app.core.db.runtime import Database
from app.core.outbox.events import Event
from app.core.security.jwt import JwtKeySet
from app.jobs.streaks.processor import streak_reconcile_effect
from app.main import create_app

ROOT = Path(__file__).resolve().parents[4]


def _rsa_pem_pair() -> tuple[str, str]:
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    priv = key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    ).decode()
    pub = (
        key.public_key()
        .public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)
        .decode()
    )
    return priv, pub


def test_streaks_and_history_live(monkeypatch: pytest.MonkeyPatch) -> None:
    with asyncio.Runner(loop_factory=asyncio.SelectorEventLoop) as runner:
        runner.run(_exercise_streaks(monkeypatch))


async def _exercise_streaks(monkeypatch: pytest.MonkeyPatch) -> None:
    secret = secrets.token_hex(32)
    redis_secret = secrets.token_hex(32)
    app_secret = secrets.token_hex(32)
    priv, pub = _rsa_pem_pair()
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("APP_SECRET", app_secret)
    monkeypatch.setenv("DB_HOST", "127.0.0.1")
    monkeypatch.setenv("REDIS_HOST", "127.0.0.1")
    monkeypatch.setenv("REDIS_PASSWORD", redis_secret)
    monkeypatch.setenv("LIMIT_HMAC_KEY", secrets.token_hex(32))
    monkeypatch.setenv("OTP_HMAC_KEY", secrets.token_hex(32))
    monkeypatch.setenv("REFRESH_HMAC_KEY", secrets.token_hex(32))
    monkeypatch.setenv("SAFETY_LIMIT_PER_MINUTE", "120")
    monkeypatch.setenv("JWT_ISSUER", "risecircle-test")
    monkeypatch.setenv("JWT_AUDIENCE", "risecircle-api")
    monkeypatch.setenv("JWT_PRIVATE_KEY", priv)
    monkeypatch.setenv("JWT_PUBLIC_KEYS", json.dumps({"s30-kid": pub}))
    monkeypatch.setenv("JWT_ACTIVE_KID", "s30-kid")

    pg_box = (
        DockerContainer("postgres:17.6-bookworm")
        .with_exposed_ports(5432)
        .with_env("POSTGRES_PASSWORD", secret)
        .with_env("POSTGRES_DB", "rise_test")
    )
    redis_box = (
        DockerContainer("redis:7.4.12-bookworm")
        .with_exposed_ports(6379)
        .with_command(f"redis-server --requirepass {redis_secret}")
    )

    with pg_box, redis_box:
        db_port = int(pg_box.get_exposed_port(5432))
        redis_port = int(redis_box.get_exposed_port(6379))
        monkeypatch.setenv("DB_PORT", str(db_port))
        monkeypatch.setenv("REDIS_PORT", str(redis_port))

        for _ in range(60):
            try:
                admin = psycopg.connect(
                    host="127.0.0.1",
                    port=db_port,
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
                pwd = secrets.token_hex(32)
                monkeypatch.setenv("DB_" + role.upper() + "_PASSWORD", pwd)
                admin.execute(
                    sql.SQL("ALTER ROLE {} PASSWORD {}").format(
                        sql.Identifier(role), sql.Literal(pwd)
                    )
                )

        cfg = Config(str(ROOT / "backend/alembic.ini"))
        cfg.set_main_option("script_location", str(ROOT / "backend/migrations"))
        command.upgrade(cfg, "s30_001")
        monkeypatch.delenv("DB_MIGRATOR_PASSWORD", raising=False)

        alice, bob = uuid4(), uuid4()
        s_alice, s_bob = uuid4(), uuid4()
        keys = JwtKeySet.from_env()

        with (
            psycopg.connect(
                host="127.0.0.1",
                port=db_port,
                user="postgres",
                password=secret,
                dbname="rise_test",
            ) as owner_conn,
            owner_conn.transaction(),
        ):
            owner_conn.execute("SET LOCAL ROLE rise_owner")
            for pid, sid in ((alice, s_alice), (bob, s_bob)):
                owner_conn.execute(
                    "INSERT INTO identity.principals(id, kind, state, created_at, activated_at) "
                    "VALUES (%s, 'user', 'active', clock_timestamp(), clock_timestamp())",
                    (pid,),
                )
                owner_conn.execute(
                    "INSERT INTO profile.zone_periods("
                    "id, principal_id, zone, effective_from, week_key"
                    ") VALUES (%s, %s, 'UTC', clock_timestamp(), '2026-W50')",
                    (uuid4(), pid),
                )
                owner_conn.execute(
                    "INSERT INTO sessions.sessions("
                    "id, principal_id, family_id, device_id, created_at, expires_at, last_seen_at"
                    ") VALUES (%s, %s, %s, 'dev', clock_timestamp(), "
                    "clock_timestamp() + interval '1 day', clock_timestamp())",
                    (sid, pid, uuid4()),
                )

        h_alice = {"Authorization": f"Bearer {keys.issue_access(alice, s_alice)[0]}"}
        h_bob = {"Authorization": f"Bearer {keys.issue_access(bob, s_bob)[0]}"}

        app = create_app()
        worker_db = Database("worker")
        try:
            async with (
                app.router.lifespan_context(app),
                AsyncClient(transport=ASGITransport(app=app), base_url="http://localhost") as cli,
            ):
                g1 = await cli.post(
                    "/v1/goals",
                    headers=h_alice,
                    json={"title": "Walk", "target": 10, "unit": "minutes"},
                )
                assert g1.status_code == 201
                g1_id = g1.json()["id"]

                today = datetime.now(UTC).date()
                yesterday = today - timedelta(days=1)
                two_days_ago = today - timedelta(days=2)

                # Seed closed days: two_days_ago (kept), yesterday (kept), today (unfinished).
                with (
                    psycopg.connect(
                        host="127.0.0.1",
                        port=db_port,
                        user="postgres",
                        password=secret,
                        dbname="rise_test",
                    ) as owner_conn,
                    owner_conn.transaction(),
                ):
                    owner_conn.execute("SET LOCAL ROLE rise_owner")
                    owner_conn.execute(
                        "UPDATE goals.goals SET created_local_date = %s WHERE id = %s",
                        (two_days_ago, g1_id),
                    )
                    owner_conn.execute(
                        "INSERT INTO goals.goal_revisions("
                        "id, goal_id, owner_id, effective_date, daily_target"
                        ") VALUES (%s, %s, %s, %s, 10)",
                        (uuid4(), g1_id, alice, two_days_ago),
                    )
                    for d, total, kept in (
                        (two_days_ago, 12, True),
                        (yesterday, 10, True),
                    ):
                        owner_conn.execute(
                            "INSERT INTO goals.goal_instances("
                            "id, goal_id, owner_id, local_date, target_snapshot, "
                            "unit_snapshot, logged_total, kept"
                            ") VALUES (%s, %s, %s, %s, 10, 'minutes', %s, %s)",
                            (uuid4(), g1_id, alice, d, total, kept),
                        )

                # Unfinished today does NOT break yesterday's 2-day streak!
                hist1 = await cli.get(f"/v1/goals/{g1_id}/history", headers=h_alice)
                assert hist1.status_code == 200
                assert hist1.json()["current_streak"] == 2

                # Complete today -> streak becomes 3!
                l_today = await cli.post(
                    f"/v1/goals/{g1_id}/logs",
                    headers=h_alice,
                    json={"client_uuid": str(uuid4()), "amount": 10, "date": today.isoformat()},
                )
                assert l_today.status_code == 201
                log_id = l_today.json()["id"]

                ev = Event(
                    event_id=uuid4(),
                    stream=uuid4(),
                    seq=1,
                    kind="activity.log.revised",
                    resource_id=UUID(log_id),
                    version=1,
                    occurred_at=datetime.now(UTC),
                )
                async with worker_db.transaction() as session:
                    await streak_reconcile_effect(session, ev)
                    await streak_reconcile_effect(session, ev)

                hist2 = await cli.get(f"/v1/goals/{g1_id}/history", headers=h_alice)
                assert hist2.status_code == 200
                assert hist2.json()["current_streak"] == 3

                # Late correction: mark yesterday unkept -> streak repairs to 1 (today only)!
                with (
                    psycopg.connect(
                        host="127.0.0.1",
                        port=db_port,
                        user="postgres",
                        password=secret,
                        dbname="rise_test",
                    ) as owner_conn,
                    owner_conn.transaction(),
                ):
                    owner_conn.execute("SET LOCAL ROLE rise_owner")
                    owner_conn.execute(
                        "UPDATE goals.goal_instances SET logged_total = 0, kept = false "
                        "WHERE goal_id = %s AND local_date = %s",
                        (g1_id, yesterday),
                    )

                hist3 = await cli.get(f"/v1/goals/{g1_id}/history", headers=h_alice)
                assert hist3.status_code == 200
                assert hist3.json()["current_streak"] == 1

                # Cross-owner isolation.
                assert (
                    await cli.get(f"/v1/goals/{g1_id}/history", headers=h_bob)
                ).status_code == 404

                # API DELETE /v1/logs/{log_id} of an earlier winning log + double
                # streak_reconcile_effect replay vs full recalculation.
                g2 = await cli.post(
                    "/v1/goals",
                    headers=h_alice,
                    json={"title": "Read", "target": 10, "unit": "minutes"},
                )
                assert g2.status_code == 201
                g2_id = g2.json()["id"]
                y_inst_id = uuid4()
                y_win_log_id = uuid4()
                y_part_log_id = uuid4()
                yesterday_ts = datetime.combine(
                    yesterday, datetime.min.time(), tzinfo=UTC
                ) + timedelta(hours=9)

                with (
                    psycopg.connect(
                        host="127.0.0.1",
                        port=db_port,
                        user="postgres",
                        password=secret,
                        dbname="rise_test",
                    ) as owner_conn,
                    owner_conn.transaction(),
                ):
                    owner_conn.execute("SET LOCAL ROLE rise_owner")
                    owner_conn.execute(
                        "UPDATE goals.goals SET created_local_date = %s WHERE id = %s",
                        (two_days_ago, g2_id),
                    )
                    owner_conn.execute(
                        "INSERT INTO goals.goal_revisions("
                        "id, goal_id, owner_id, effective_date, daily_target"
                        ") VALUES (%s, %s, %s, %s, 10)",
                        (uuid4(), g2_id, alice, two_days_ago),
                    )
                    owner_conn.execute(
                        "INSERT INTO goals.goal_instances("
                        "id, goal_id, owner_id, local_date, target_snapshot, "
                        "unit_snapshot, logged_total, kept"
                        ") VALUES (%s, %s, %s, %s, 10, 'minutes', 12, true), "
                        "(%s, %s, %s, %s, 10, 'minutes', 14, true)",
                        (uuid4(), g2_id, alice, two_days_ago, y_inst_id, g2_id, alice, yesterday),
                    )
                    owner_conn.execute(
                        "INSERT INTO activity.activity_logs("
                        "id, owner_id, goal_id, instance_id, client_uuid, local_date, "
                        "amount, version, logged_at, updated_at, deleted_at"
                        ") VALUES "
                        "(%s, %s, %s, %s, %s, %s, 10, 1, %s, %s, NULL), "
                        "(%s, %s, %s, %s, %s, %s, 4, 1, %s, %s, NULL)",
                        (
                            y_win_log_id,
                            alice,
                            g2_id,
                            y_inst_id,
                            uuid4(),
                            yesterday,
                            yesterday_ts,
                            yesterday_ts,
                            y_part_log_id,
                            alice,
                            g2_id,
                            y_inst_id,
                            uuid4(),
                            yesterday,
                            yesterday_ts + timedelta(hours=1),
                            yesterday_ts + timedelta(hours=1),
                        ),
                    )

                l2_today = await cli.post(
                    f"/v1/goals/{g2_id}/logs",
                    headers=h_alice,
                    json={"client_uuid": str(uuid4()), "amount": 10, "date": today.isoformat()},
                )
                assert l2_today.status_code == 201
                ev_create = Event(
                    event_id=uuid4(),
                    stream=uuid4(),
                    seq=1,
                    kind="activity.log.revised",
                    resource_id=UUID(l2_today.json()["id"]),
                    version=1,
                    occurred_at=datetime.now(UTC),
                )
                async with worker_db.transaction() as session:
                    await streak_reconcile_effect(session, ev_create)

                hist_before_del = await cli.get(f"/v1/goals/{g2_id}/history", headers=h_alice)
                assert hist_before_del.status_code == 200
                assert hist_before_del.json()["current_streak"] == 3

                del_resp = await cli.delete(f"/v1/logs/{y_win_log_id}", headers=h_alice)
                assert del_resp.status_code == 204
                # Repeating DELETE on an already-deleted log returns 404.
                assert (
                    await cli.delete(f"/v1/logs/{y_win_log_id}", headers=h_alice)
                ).status_code == 404

                with (
                    psycopg.connect(
                        host="127.0.0.1",
                        port=db_port,
                        user="postgres",
                        password=secret,
                        dbname="rise_test",
                    ) as owner_conn,
                    owner_conn.transaction(),
                ):
                    owner_conn.execute("SET LOCAL ROLE rise_owner")
                    del_row = owner_conn.execute(
                        "SELECT deleted_at FROM activity.activity_logs WHERE id = %s",
                        (y_win_log_id,),
                    ).fetchone()
                    assert del_row is not None and del_row[0] is not None
                    y_inst_row = owner_conn.execute(
                        "SELECT logged_total, kept FROM goals.goal_instances WHERE id = %s",
                        (y_inst_id,),
                    ).fetchone()
                    assert y_inst_row == (4, False)

                ev_del = Event(
                    event_id=uuid4(),
                    stream=y_win_log_id,
                    seq=2,
                    kind="activity.log.revised",
                    resource_id=y_win_log_id,
                    version=2,
                    occurred_at=datetime.now(UTC),
                )
                async with worker_db.transaction() as session:
                    await streak_reconcile_effect(session, ev_del)
                    await streak_reconcile_effect(session, ev_del)

                with (
                    psycopg.connect(
                        host="127.0.0.1",
                        port=db_port,
                        user="postgres",
                        password=secret,
                        dbname="rise_test",
                    ) as owner_conn,
                    owner_conn.transaction(),
                ):
                    owner_conn.execute("SET LOCAL ROLE rise_owner")
                    replay_state = owner_conn.execute(
                        "SELECT current_streak, last_streak_update_date, projection_version "
                        "FROM goals.streak_state WHERE goal_id = %s",
                        (g2_id,),
                    ).fetchone()
                    replay_days = owner_conn.execute(
                        "SELECT local_date, kept, logged_total, target_snapshot "
                        "FROM goals.goal_days WHERE goal_id = %s ORDER BY local_date ASC",
                        (g2_id,),
                    ).fetchall()
                    full_recalc = owner_conn.execute(
                        "SELECT current_streak, projection_version "
                        "FROM goals.reconcile_goal_streaks(%s)",
                        (g2_id,),
                    ).fetchone()
                    recalc_state = owner_conn.execute(
                        "SELECT current_streak, last_streak_update_date, projection_version "
                        "FROM goals.streak_state WHERE goal_id = %s",
                        (g2_id,),
                    ).fetchone()
                    recalc_days = owner_conn.execute(
                        "SELECT local_date, kept, logged_total, target_snapshot "
                        "FROM goals.goal_days WHERE goal_id = %s ORDER BY local_date ASC",
                        (g2_id,),
                    ).fetchall()

                assert replay_state is not None
                assert full_recalc is not None
                assert recalc_state is not None
                assert replay_state[0] == 1
                assert replay_state[0] == full_recalc[0] == recalc_state[0]
                assert replay_state[1] == recalc_state[1] == today
                assert recalc_state[2] == replay_state[2] + 1
                assert (
                    replay_days
                    == recalc_days
                    == [
                        (two_days_ago, True, 12, 10),
                        (yesterday, False, 4, 10),
                        (today, True, 10, 10),
                    ]
                )

                hist_after_del = await cli.get(f"/v1/goals/{g2_id}/history", headers=h_alice)
                assert hist_after_del.status_code == 200
                body_after_del = hist_after_del.json()
                assert body_after_del["current_streak"] == 1
                by_date = {d["local_date"]: d for d in body_after_del["items"]}
                assert by_date[two_days_ago.isoformat()]["kept"] is True
                assert by_date[two_days_ago.isoformat()]["amount"] == 12
                assert by_date[two_days_ago.isoformat()]["closed"] is True
                assert by_date[yesterday.isoformat()]["kept"] is False
                assert by_date[yesterday.isoformat()]["amount"] == 4
                assert by_date[yesterday.isoformat()]["closed"] is True
                assert by_date[today.isoformat()]["kept"] is True
                assert by_date[today.isoformat()]["amount"] == 10
                assert by_date[today.isoformat()]["closed"] is False
                assert (
                    await cli.get(f"/v1/goals/{g2_id}/history", headers=h_bob)
                ).status_code == 404
        finally:
            await worker_db.engine.dispose()
