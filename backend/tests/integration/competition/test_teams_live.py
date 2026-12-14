"""Live PostgreSQL + Redis + FastAPI tests for S59 consenting pairs & teams."""

from __future__ import annotations

import asyncio
import json
import secrets
import time
from datetime import UTC, date, datetime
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
from testcontainers.core.container import DockerContainer

from app.core.db.runtime import Database
from app.core.security.jwt import JwtKeySet
from app.domains.competition.teams.service import (
    lock_week_rosters,
    withdraw_member_from_rosters,
)
from app.domains.competition.weeks.service import recompute_week_standings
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
        .public_bytes(
            serialization.Encoding.PEM,
            serialization.PublicFormat.SubjectPublicKeyInfo,
        )
        .decode()
    )
    return priv, pub


def test_teams_and_pairs_live(monkeypatch: pytest.MonkeyPatch) -> None:
    with asyncio.Runner(loop_factory=asyncio.SelectorEventLoop) as runner:
        runner.run(_exercise_teams_live(monkeypatch))


async def _exercise_teams_live(monkeypatch: pytest.MonkeyPatch) -> None:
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
    monkeypatch.setenv("JWT_PUBLIC_KEYS", json.dumps({"test-s59": pub}))
    monkeypatch.setenv("JWT_ACTIVE_KID", "test-s59")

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

        pids = [uuid4() for _ in range(8)]
        sids = [uuid4() for _ in range(8)]
        outsider_id = uuid4()
        circle_id = uuid4()
        other_circle_id = uuid4()
        ws = date(2026, 10, 5)
        now = datetime.now(UTC)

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
                for uid, sid in [*zip(pids, sids, strict=True), (outsider_id, uuid4())]:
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
                    "VALUES (%s, 'Teams Circle', 'teams circle', 10, %s, 'h'), "
                    "(%s, 'Other Circle', 'other circle', 6, %s, 'h')",
                    (circle_id, pids[0], other_circle_id, outsider_id),
                )
                for idx, pid in enumerate(pids):
                    admin.execute(
                        "INSERT INTO circles.membership_periods "
                        "(id, circle_id, principal_id, role, joined_at) "
                        "VALUES (%s, %s, %s, %s, clock_timestamp() - interval '1 hour')",
                        (uuid4(), circle_id, pid, "leader" if idx == 0 else "member"),
                    )
                admin.execute(
                    "INSERT INTO circles.membership_periods "
                    "(id, circle_id, principal_id, role, joined_at) "
                    "VALUES (%s, %s, %s, 'leader', clock_timestamp() - interval '1 hour')",
                    (uuid4(), other_circle_id, outsider_id),
                )
                admin.execute(
                    "INSERT INTO safety.user_blocks "
                    "(id, blocker_id, blocked_id, active, created_at, updated_at) "
                    "VALUES (%s, %s, %s, true, %s, %s)",
                    (uuid4(), pids[6], pids[7], now, now),
                )
                scores = {
                    pids[0]: 30,
                    pids[1]: 20,
                    pids[2]: 40,
                    pids[3]: 10,
                    pids[4]: 50,
                    pids[5]: 30,
                    pids[6]: 20,
                    pids[7]: 40,
                }
                admin.execute("SELECT set_config('rise.scope', 'worker:test', true)")
                for pid, pts in scores.items():
                    admin.execute(
                        "INSERT INTO competition.member_days "
                        "(id, circle_id, principal_id, local_date, win_points, revision, "
                        " observation_revision, usage_available, usage_points, total_points, "
                        " policy_version, closed_at) "
                        "VALUES (%s, %s, %s, %s, %s, 1, 1, true, 0, %s, 1, %s)",
                        (uuid4(), circle_id, pid, ws, min(30, pts), pts, now),
                    )

        app = create_app()
        keys = JwtKeySet.from_env()
        hdrs = {
            pid: {"Authorization": f"Bearer {keys.issue_access(pid, sid)[0]}"}
            for pid, sid in zip(pids, sids, strict=True)
        }

        async with (
            app.router.lifespan_context(app),
            AsyncClient(transport=ASGITransport(app=app), base_url="http://localhost") as cli,
        ):
            # 1. Validation & security checks
            bad_pair = await cli.post(
                f"/v1/circles/{circle_id}/teams",
                headers=hdrs[pids[0]],
                json={"format": "pair", "week": ws.isoformat(), "member_ids": [str(pids[0])]},
            )
            assert bad_pair.status_code == 422

            cross_circle = await cli.post(
                f"/v1/circles/{circle_id}/teams",
                headers=hdrs[pids[0]],
                json={
                    "format": "pair",
                    "week": ws.isoformat(),
                    "member_ids": [str(outsider_id)],
                },
            )
            assert cross_circle.status_code == 403

            blocked_team = await cli.post(
                f"/v1/circles/{circle_id}/teams",
                headers=hdrs[pids[6]],
                json={"format": "pair", "week": ws.isoformat(), "member_ids": [str(pids[7])]},
            )
            assert blocked_team.status_code == 403

            # 2. Pair A (pids[0]+pids[1]) and conflicting incomplete Pair C (pids[2]+pids[1])
            r_a = await cli.post(
                f"/v1/circles/{circle_id}/teams",
                headers=hdrs[pids[0]],
                json={
                    "format": "pair",
                    "week": ws.isoformat(),
                    "member_ids": [str(pids[1])],
                    "name": "Pair A",
                },
            )
            assert r_a.status_code == 201
            assert r_a.json()["status"] == "forming"

            r_c = await cli.post(
                f"/v1/circles/{circle_id}/teams",
                headers=hdrs[pids[2]],
                json={
                    "format": "pair",
                    "week": ws.isoformat(),
                    "member_ids": [str(pids[1])],
                    "name": "Pair C",
                },
            )
            assert r_c.status_code == 201

            invites = (await cli.get("/v1/me/team-invites", headers=hdrs[pids[1]])).json()[
                "invites"
            ]
            assert len(invites) == 2
            inv_a = next(i for i in invites if i["team_name"] == "Pair A")
            inv_c = next(i for i in invites if i["team_name"] == "Pair C")

            acc_a = await cli.post(
                f"/v1/team-invites/{inv_a['invite_id']}/decision",
                headers=hdrs[pids[1]],
                json={"decision": "accept"},
            )
            assert acc_a.status_code == 200
            assert acc_a.json()["status"] == "accepted"

            # Double enrollment conflict -> 409
            acc_c = await cli.post(
                f"/v1/team-invites/{inv_c['invite_id']}/decision",
                headers=hdrs[pids[1]],
                json={"decision": "accept"},
            )
            assert acc_c.status_code == 409

            # 3. Pair B (pids[3]+pids[7]) = 10 + 40 = 50 -> exact tie with Pair A (30 + 20 = 50)
            r_b = await cli.post(
                f"/v1/circles/{circle_id}/teams",
                headers=hdrs[pids[3]],
                json={
                    "format": "pair",
                    "week": ws.isoformat(),
                    "member_ids": [str(pids[7])],
                    "name": "Pair B",
                },
            )
            assert r_b.status_code == 201
            inv_b = (await cli.get("/v1/me/team-invites", headers=hdrs[pids[7]])).json()["invites"][
                0
            ]
            assert (
                await cli.post(
                    f"/v1/team-invites/{inv_b['invite_id']}/decision",
                    headers=hdrs[pids[7]],
                    json={"decision": "accept"},
                )
            ).status_code == 200

            # 4. Team One (pids[4], pids[5], pids[6]) = 50 + 30 + 20 = 100/3 = 33.33
            r_t1 = await cli.post(
                f"/v1/circles/{circle_id}/teams",
                headers=hdrs[pids[4]],
                json={
                    "format": "team",
                    "week": ws.isoformat(),
                    "member_ids": [str(pids[5]), str(pids[6])],
                    "name": "Team One",
                },
            )
            assert r_t1.status_code == 201
            for member in (pids[5], pids[6]):
                m_inv = (await cli.get("/v1/me/team-invites", headers=hdrs[member])).json()[
                    "invites"
                ][0]
                assert (
                    await cli.post(
                        f"/v1/team-invites/{m_inv['invite_id']}/decision",
                        headers=hdrs[member],
                        json={"decision": "accept"},
                    )
                ).status_code == 200

        # Lock rosters & compute standings
        worker_db = Database("worker")
        try:
            async with worker_db.transaction() as session:
                locked, ineligible = await lock_week_rosters(
                    session, circle_id=circle_id, week_start=ws, as_of=now
                )
                assert locked == 3  # Pair A, Pair B, Team One
                assert ineligible == 1  # Pair C (forming)
                await recompute_week_standings(
                    session, circle_id=circle_id, week_start=ws, provisional=False, as_of=now
                )
        finally:
            await worker_db.engine.dispose()

        async with (
            app.router.lifespan_context(app),
            AsyncClient(transport=ASGITransport(app=app), base_url="http://localhost") as cli,
        ):
            pair_board = await cli.get(
                f"/v1/circles/{circle_id}/rankings?week={ws.isoformat()}&format=pair",
                headers=hdrs[pids[0]],
            )
            assert pair_board.status_code == 200
            p_entries = pair_board.json()["team_entries"]
            assert len(p_entries) == 2
            assert [e["rank"] for e in p_entries] == [1, 1]
            assert p_entries[0]["display_score"] == 25.0

            team_board = await cli.get(
                f"/v1/circles/{circle_id}/rankings?week={ws.isoformat()}&format=team",
                headers=hdrs[pids[0]],
            )
            assert team_board.status_code == 200
            t_entries = team_board.json()["team_entries"]
            assert len(t_entries) == 1
            assert t_entries[0]["numerator"] == 100
            assert t_entries[0]["denominator"] == 3
            assert t_entries[0]["display_score"] == 33.33

        # Withdraw low-scoring member pids[6] (score 20) -> numerator=80, denominator stays 3
        worker_db2 = Database("worker")
        try:
            async with worker_db2.transaction() as session:
                withdrawn = await withdraw_member_from_rosters(
                    session, circle_id=circle_id, principal_id=pids[6], as_of=now
                )
                assert withdrawn == 1
                await recompute_week_standings(
                    session, circle_id=circle_id, week_start=ws, provisional=False, as_of=now
                )
        finally:
            await worker_db2.engine.dispose()

        async with (
            app.router.lifespan_context(app),
            AsyncClient(transport=ASGITransport(app=app), base_url="http://localhost") as cli,
        ):
            team_board_after = await cli.get(
                f"/v1/circles/{circle_id}/rankings?week={ws.isoformat()}&format=team",
                headers=hdrs[pids[0]],
            )
            assert team_board_after.status_code == 200
            after_entry = team_board_after.json()["team_entries"][0]
            assert after_entry["numerator"] == 80
            assert after_entry["denominator"] == 3
            assert after_entry["display_score"] == 26.67
