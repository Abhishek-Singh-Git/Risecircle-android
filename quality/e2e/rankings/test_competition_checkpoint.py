"""S61 live competition checkpoint: out-of-order replay, XP reversal, EXPLAIN, security."""
# ruff: noqa: S101

from __future__ import annotations

import asyncio
import json
import secrets
import time
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import psycopg
import pytest
from alembic import command
from alembic.config import Config
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from httpx import ASGITransport, AsyncClient
from psycopg import sql
from sqlalchemy import text
from testcontainers.core.container import DockerContainer

from app.core.db.runtime import Database
from app.core.security.jwt import JwtKeySet
from app.domains.challenges.hooks.service import on_challenge_result_changed
from app.domains.competition.daily.service import apply_daily_usage_observation
from app.domains.competition.weeks.service import recompute_week_standings
from app.main import create_app

ROOT = Path(__file__).resolve().parents[3]


def _rsa_pem_pair() -> tuple[str, str]:
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    priv = key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    ).decode()
    pub = (
        key.public_key()
        .public_bytes(
            serialization.Encoding.PEM,
            serialization.PublicFormat.SubjectPublicKeyInfo,
        )
        .decode()
    )
    return priv, pub


def test_competition_checkpoint_live(monkeypatch: pytest.MonkeyPatch) -> None:
    with asyncio.Runner(loop_factory=asyncio.SelectorEventLoop) as runner:
        runner.run(_exercise_checkpoint(monkeypatch))


async def _exercise_checkpoint(monkeypatch: pytest.MonkeyPatch) -> None:
    priv, pub = _rsa_pem_pair()
    secret = secrets.token_hex(32)
    redis_secret = secrets.token_hex(32)

    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("APP_SECRET", secrets.token_hex(32))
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
    monkeypatch.setenv("JWT_PUBLIC_KEYS", json.dumps({"test-s61": pub}))
    monkeypatch.setenv("JWT_ACTIVE_KID", "test-s61")

    pg_box = DockerContainer("postgres:17.6-bookworm").with_exposed_ports(5432)
    pg_box.with_env("POSTGRES_PASSWORD", secret).with_env("POSTGRES_DB", "rise_test")
    redis_box = (
        DockerContainer("redis:7.4.12-bookworm")
        .with_exposed_ports(6379)
        .with_command(f"redis-server --requirepass {redis_secret}")
    )

    with pg_box, redis_box:
        pg_port = int(pg_box.get_exposed_port(5432))
        redis_port = int(redis_box.get_exposed_port(6379))
        monkeypatch.setenv("DB_PORT", str(pg_port))
        monkeypatch.setenv("REDIS_PORT", str(redis_port))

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

        p1_id, rev_id, outsider_id = uuid4(), uuid4(), uuid4()
        s1, s_rev, s_out = uuid4(), uuid4(), uuid4()
        circle_id = uuid4()
        day = date(2026, 12, 7)
        now = datetime.now(UTC)
        ch_ids = [uuid4() for _ in range(4)]
        a_ids = [uuid4() for _ in range(4)]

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
                for uid, sid in ((p1_id, s1), (rev_id, s_rev), (outsider_id, s_out)):
                    admin.execute(
                        "INSERT INTO identity.principals "
                        "(id, kind, state, created_at, activated_at) "
                        "VALUES (%s, 'user', 'active', clock_timestamp(), clock_timestamp())",
                        (uid,),
                    )
                    admin.execute(
                        "INSERT INTO sessions.sessions "
                        "(id, principal_id, family_id, device_id, created_at, expires_at, "
                        "last_seen_at) VALUES (%s, %s, %s, 'dev', clock_timestamp(), "
                        "clock_timestamp() + interval '1 day', clock_timestamp())",
                        (sid, uid, uuid4()),
                    )
                admin.execute(
                    "INSERT INTO circles.circles "
                    "(id, name_display, name_normalized, capacity, leader_id, invite_secret_hash) "
                    "VALUES (%s, 'Checkpoint Circle', 'checkpoint circle', 6, %s, 'h')",
                    (circle_id, p1_id),
                )
                for idx, uid in enumerate((p1_id, rev_id)):
                    admin.execute(
                        "INSERT INTO circles.membership_periods "
                        "(id, circle_id, principal_id, role, joined_at) "
                        "VALUES (%s, %s, %s, %s, clock_timestamp() - interval '1 hour')",
                        (uuid4(), circle_id, uid, "leader" if idx == 0 else "member"),
                    )
                admin.execute("SELECT set_config('rise.scope', 'worker:challenges', true)")
                for idx, (cid, aid, out) in enumerate(
                    zip(
                        ch_ids[:3],
                        a_ids[:3],
                        ("passed", "passed", "unreviewed_pass"),
                        strict=True,
                    )
                ):
                    admin.execute(
                        "INSERT INTO challenges.challenges "
                        "(id, circle_id, creator_id, conditions, deadline, mode) "
                        "VALUES (%s, %s, %s, %s, %s, 'manual_proof')",
                        (cid, circle_id, rev_id, f"Win {idx}", now + timedelta(days=1)),
                    )
                    admin.execute(
                        "INSERT INTO challenges.challenge_attempts "
                        "(id, challenge_id, circle_id, participant_id, reviewer_id, "
                        "mode, state, version, deadline, settled_at) "
                        "VALUES (%s, %s, %s, %s, %s, 'manual_proof', %s, 4, %s, %s)",
                        (aid, cid, circle_id, p1_id, rev_id, out, now + timedelta(days=1), now),
                    )
                    admin.execute(
                        "INSERT INTO challenges.attempt_results "
                        "(attempt_id, outcome, reason, source, "
                        "revision, qualification_date, resolved_at) "
                        "VALUES (%s, %s, 'test', 'human_review', 1, %s, %s)",
                        (aid, out, day, now + timedelta(seconds=idx)),
                    )
                admin.execute(
                    "INSERT INTO challenges.challenges "
                    "(id, circle_id, creator_id, conditions, deadline, mode) "
                    "VALUES (%s, %s, %s, 'Win 3', %s, 'manual_proof')",
                    (ch_ids[3], circle_id, rev_id, now + timedelta(days=1)),
                )
                admin.execute(
                    "INSERT INTO challenges.challenge_attempts "
                    "(id, challenge_id, circle_id, participant_id, reviewer_id, "
                    "mode, state, version, deadline, settled_at) "
                    "VALUES (%s, %s, %s, %s, %s, 'manual_proof', 'passed', 4, %s, %s)",
                    (a_ids[3], ch_ids[3], circle_id, p1_id, rev_id, now + timedelta(days=1), now),
                )

        worker_db = Database("worker")
        try:
            async with worker_db.transaction() as session:
                # 10+10+5 and 180 min (10800s) -> 25 + 15 = 40
                await on_challenge_result_changed(
                    session,
                    member_id=p1_id,
                    circle_id=circle_id,
                    local_date=day,
                    cause_id=a_ids[2],
                )
                await apply_daily_usage_observation(
                    session,
                    member_id=p1_id,
                    circle_id=circle_id,
                    local_date=day,
                    observation_revision=1,
                    observed_seconds=10800,
                    complete=True,
                    day_closed=True,
                    now=now,
                )
                row = (
                    await session.execute(
                        text(
                            "SELECT win_points, usage_points, total_points "
                            "FROM competition.member_days "
                            "WHERE circle_id = :cid AND principal_id = :pid AND local_date = :d"
                        ),
                        {"cid": circle_id, "pid": p1_id, "d": day},
                    )
                ).one()
                assert (row.win_points, row.usage_points, row.total_points) == (25, 15, 40)

                # Fourth verified replaces 5 -> 30 + 15 = 45
                await session.execute(
                    text("SELECT set_config('rise.scope', 'worker:challenges', true)")
                )
                await session.execute(
                    text(
                        "INSERT INTO challenges.attempt_results "
                        "(attempt_id, outcome, reason, source, "
                        "revision, qualification_date, resolved_at) "
                        "VALUES (:aid, 'passed', 'test', 'human_review', 1, :qd, :ts)"
                    ),
                    {"aid": a_ids[3], "qd": day, "ts": now + timedelta(seconds=5)},
                )
                await on_challenge_result_changed(
                    session,
                    member_id=p1_id,
                    circle_id=circle_id,
                    local_date=day,
                    cause_id=a_ids[3],
                )
                # Duplicate replay at same cause_id must be idempotent
                await on_challenge_result_changed(
                    session,
                    member_id=p1_id,
                    circle_id=circle_id,
                    local_date=day,
                    cause_id=a_ids[3],
                )
                row2 = (
                    await session.execute(
                        text(
                            "SELECT win_points, usage_points, total_points "
                            "FROM competition.member_days "
                            "WHERE circle_id = :cid AND principal_id = :pid AND local_date = :d"
                        ),
                        {"cid": circle_id, "pid": p1_id, "d": day},
                    )
                ).one()
                assert (row2.win_points, row2.usage_points, row2.total_points) == (30, 15, 45)
                xp_45 = (
                    await session.execute(
                        text(
                            "SELECT xp_total, verified_win_count FROM competition.xp_balances "
                            "WHERE principal_id = :pid"
                        ),
                        {"pid": p1_id},
                    )
                ).one()
                assert (xp_45.xp_total, xp_45.verified_win_count) == (30, 3)

                # Remove fourth verified -> back to 40 and XP reversed
                await session.execute(
                    text("SELECT set_config('rise.scope', 'worker:challenges', true)")
                )
                await session.execute(
                    text(
                        "UPDATE challenges.attempt_results "
                        "SET outcome = 'failed', revision = 2 WHERE attempt_id = :aid"
                    ),
                    {"aid": a_ids[3]},
                )
                await on_challenge_result_changed(
                    session,
                    member_id=p1_id,
                    circle_id=circle_id,
                    local_date=day,
                    cause_id=uuid4(),
                )
                row3 = (
                    await session.execute(
                        text(
                            "SELECT win_points, usage_points, total_points "
                            "FROM competition.member_days "
                            "WHERE circle_id = :cid AND principal_id = :pid AND local_date = :d"
                        ),
                        {"cid": circle_id, "pid": p1_id, "d": day},
                    )
                ).one()
                assert (row3.win_points, row3.usage_points, row3.total_points) == (25, 15, 40)
                xp_40 = (
                    await session.execute(
                        text(
                            "SELECT xp_total, verified_win_count FROM competition.xp_balances "
                            "WHERE principal_id = :pid"
                        ),
                        {"pid": p1_id},
                    )
                ).one()
                assert (xp_40.xp_total, xp_40.verified_win_count) == (25, 2)

                await recompute_week_standings(
                    session, circle_id=circle_id, week_start=day, provisional=False, as_of=now
                )
                plan = (
                    await session.execute(
                        text(
                            "EXPLAIN (ANALYZE, BUFFERS) "
                            "SELECT principal_id, rank, score FROM competition.standings "
                            "WHERE week_id = (SELECT id FROM competition.competition_weeks "
                            "WHERE circle_id = :cid AND week_start = :ws) "
                            "AND revision = 1 ORDER BY rank ASC"
                        ),
                        {"cid": circle_id, "ws": day},
                    )
                ).all()
                assert len(plan) >= 1
        finally:
            await worker_db.engine.dispose()

        app = create_app()
        keys = JwtKeySet.from_env()
        p1_hdr = {"Authorization": f"Bearer {keys.issue_access(p1_id, s1)[0]}"}
        out_hdr = {"Authorization": f"Bearer {keys.issue_access(outsider_id, s_out)[0]}"}

        async with (
            app.router.lifespan_context(app),
            AsyncClient(transport=ASGITransport(app=app), base_url="http://localhost") as cli,
        ):
            r_score = await cli.get(
                f"/v1/me/scores/{day.isoformat()}?circle_id={circle_id}", headers=p1_hdr
            )
            assert r_score.status_code == 200
            assert r_score.json()["total"] == 40

            r_denied = await cli.get(
                f"/v1/circles/{circle_id}/rankings?week={day.isoformat()}", headers=out_hdr
            )
            assert r_denied.status_code == 403
