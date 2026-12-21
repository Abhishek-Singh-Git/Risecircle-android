"""Live PostgreSQL + Redis + FastAPI integration tests for S38 intervention state machine."""

from __future__ import annotations

import asyncio
import json
import secrets
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import psycopg
import pytest
from alembic import command
from alembic.config import Config
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import HTTPException
from httpx import ASGITransport, AsyncClient
from psycopg import sql
from testcontainers.core.container import DockerContainer

from app.core.db.runtime import Database
from app.core.security.context import Actor, scoped
from app.core.security.jwt import JwtKeySet
from app.domains.interventions.service import evaluate_snapshot
from app.domains.interventions.wire import EvaluateSnapshotIn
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


def test_interventions_four_stage_machine_live(monkeypatch: pytest.MonkeyPatch) -> None:
    with asyncio.Runner(loop_factory=asyncio.SelectorEventLoop) as runner:
        runner.run(_exercise_interventions_live(monkeypatch))


async def _exercise_interventions_live(monkeypatch: pytest.MonkeyPatch) -> None:
    secret = secrets.token_hex(32)
    redis_secret = secrets.token_hex(32)
    priv_pem, pub_pem = _rsa_pem_pair()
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
    monkeypatch.setenv("JWT_PRIVATE_KEY", priv_pem)
    monkeypatch.setenv("JWT_PUBLIC_KEYS", json.dumps({"test-s38": pub_pem}))
    monkeypatch.setenv("JWT_ACTIVE_KID", "test-s38")

    pg_box = DockerContainer("postgres:17.6-bookworm").with_exposed_ports(5432)
    pg_box.with_env("POSTGRES_PASSWORD", secret).with_env("POSTGRES_DB", "rise_test")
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

            cfg = Config(str(ROOT / "backend" / "alembic.ini"))
            cfg.set_main_option("script_location", str(ROOT / "backend" / "migrations"))
            command.upgrade(cfg, "head")
            command.check(cfg)
            monkeypatch.delenv("DB_MIGRATOR_PASSWORD", raising=False)

            doer_id = uuid4()
            helper_id = uuid4()
            circle_id = uuid4()
            contract_id = uuid4()
            s_doer = uuid4()
            t0 = datetime(2026, 12, 14, 12, 0, tzinfo=UTC)
            today = t0.date()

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
                for pid in (doer_id, helper_id):
                    owner_conn.execute(
                        "INSERT INTO identity.principals"
                        "(id, kind, state, created_at, activated_at) "
                        "VALUES (%s, 'user', 'active', clock_timestamp(), clock_timestamp())",
                        (pid,),
                    )
                    owner_conn.execute(
                        "INSERT INTO profile.zone_periods"
                        "(id, principal_id, zone, effective_from, week_key) "
                        "VALUES (%s, %s, 'UTC', '2026-01-01T00:00:00Z', '2026-W50')",
                        (uuid4(), pid),
                    )
                owner_conn.execute(
                    "INSERT INTO sessions.sessions"
                    "(id, principal_id, family_id, device_id, created_at, expires_at, "
                    "last_seen_at) VALUES (%s, %s, %s, 'dev', clock_timestamp(), "
                    "clock_timestamp() + interval '1 day', clock_timestamp())",
                    (s_doer, doer_id, uuid4()),
                )
                owner_conn.execute(
                    "INSERT INTO circles.circles"
                    "(id, name_display, name_normalized, capacity, leader_id, invite_secret_hash) "
                    "VALUES (%s, 'Focus Circle', 'focus circle', 8, %s, 'h')",
                    (circle_id, doer_id),
                )
                owner_conn.execute(
                    "INSERT INTO circles.membership_periods"
                    "(id, circle_id, principal_id, role, joined_at) "
                    "VALUES (%s, %s, %s, 'leader', clock_timestamp() - interval '1 hour'), "
                    "(%s, %s, %s, 'member', clock_timestamp() - interval '1 hour')",
                    (uuid4(), circle_id, doer_id, uuid4(), circle_id, helper_id),
                )
                owner_conn.execute(
                    "INSERT INTO consent.contracts "
                    "(id, circle_id, doer_id, helper_id, current_version, state, expires_at) "
                    "VALUES (%s, %s, %s, %s, 1, 'active', clock_timestamp() + interval '7 days')",
                    (contract_id, circle_id, doer_id, helper_id),
                )
                owner_conn.execute(
                    "INSERT INTO consent.contract_versions "
                    "(id, contract_id, version, conditions, expires_at, state, decided_at) "
                    "VALUES (%s, %s, 1, '{}'::jsonb, clock_timestamp() + interval '7 days', "
                    "'active', clock_timestamp())",
                    (uuid4(), contract_id),
                )
                # Grant reminder, nudge, timeout (omit partner_alert intentionally)
                owner_conn.execute(
                    "INSERT INTO consent.contract_scopes (contract_id, version, scope, enabled) "
                    "VALUES (%s, 1, 'reminder', true), (%s, 1, 'nudge', true), "
                    "(%s, 1, 'timeout', true)",
                    (contract_id, contract_id, contract_id),
                )

            app = create_app()
            keys = JwtKeySet.from_env()
            doer_hdr = {"Authorization": f"Bearer {keys.issue_access(doer_id, s_doer)[0]}"}

            async with (
                app.router.lifespan_context(app),
                AsyncClient(transport=ASGITransport(app=app), base_url="http://localhost") as cli,
            ):
                # 1. Configure 30m budget via REST
                r_rules = await cli.put(
                    "/v1/me/intervention-rules",
                    json={
                        "rules": [{"app_package": "com.example.video", "daily_budget_minutes": 30}]
                    },
                    headers=doer_hdr,
                )
                assert r_rules.status_code == 200

                db: Database = app.state.database
                doer_actor = Actor(subject=doer_id)

                # 2. Live telemetry blocked before P1
                async with scoped(db, doer_actor, "interventions.eval", doer_id) as session:
                    with pytest.raises(HTTPException) as exc_live:
                        await evaluate_snapshot(
                            session,
                            snapshot=EvaluateSnapshotIn(
                                doer_id=doer_id,
                                circle_id=circle_id,
                                contract_id=contract_id,
                                helper_id=helper_id,
                                app_package="com.example.video",
                                local_date=today,
                                revision=1,
                                observed_minutes=65,
                                coverage="COMPLETE",
                                as_of=t0,
                                is_synthetic_test=False,
                            ),
                            now=t0,
                        )
                    assert exc_live.value.status_code == 403

                # 3. Stale or UNKNOWN data never escalates
                async with scoped(db, doer_actor, "interventions.eval", doer_id) as session:
                    stale_out = await evaluate_snapshot(
                        session,
                        snapshot=EvaluateSnapshotIn(
                            doer_id=doer_id,
                            circle_id=circle_id,
                            contract_id=contract_id,
                            helper_id=helper_id,
                            app_package="com.example.video",
                            local_date=today,
                            revision=1,
                            observed_minutes=65,
                            coverage="COMPLETE",
                            as_of=t0 - timedelta(minutes=40),
                            is_synthetic_test=True,
                        ),
                        now=t0,
                    )
                    assert stale_out.effects == []

                # 4. One sync crossing all thresholds emits ONLY Stage 1 (no catch-up burst)
                async with scoped(db, doer_actor, "interventions.eval", doer_id) as session:
                    s1 = await evaluate_snapshot(
                        session,
                        snapshot=EvaluateSnapshotIn(
                            doer_id=doer_id,
                            circle_id=circle_id,
                            contract_id=contract_id,
                            helper_id=helper_id,
                            app_package="com.example.video",
                            local_date=today,
                            revision=2,
                            observed_minutes=65,
                            coverage="COMPLETE",
                            as_of=t0,
                            is_synthetic_test=True,
                        ),
                        now=t0,
                    )
                    assert s1.highest_stage == 1
                    assert len(s1.effects) == 1
                    assert s1.effects[0].effect_kind == "reminder"
                    assert s1.effects[0].status == "emitted"
                    ep_id = s1.episode_id

                # 5. Cooldown (<10m) blocks Stage 2; >=10m allows Stage 2
                async with scoped(db, doer_actor, "interventions.eval", doer_id) as session:
                    cool = await evaluate_snapshot(
                        session,
                        snapshot=EvaluateSnapshotIn(
                            doer_id=doer_id,
                            circle_id=circle_id,
                            contract_id=contract_id,
                            helper_id=helper_id,
                            app_package="com.example.video",
                            local_date=today,
                            revision=3,
                            observed_minutes=65,
                            coverage="COMPLETE",
                            as_of=t0 + timedelta(minutes=5),
                            is_synthetic_test=True,
                        ),
                        now=t0 + timedelta(minutes=5),
                    )
                    assert cool.highest_stage == 1
                    assert cool.effects == []

                async with scoped(db, doer_actor, "interventions.eval", doer_id) as session:
                    s2 = await evaluate_snapshot(
                        session,
                        snapshot=EvaluateSnapshotIn(
                            doer_id=doer_id,
                            circle_id=circle_id,
                            contract_id=contract_id,
                            helper_id=helper_id,
                            app_package="com.example.video",
                            local_date=today,
                            revision=4,
                            observed_minutes=65,
                            coverage="COMPLETE",
                            as_of=t0 + timedelta(minutes=10),
                            is_synthetic_test=True,
                        ),
                        now=t0 + timedelta(minutes=10),
                    )
                    assert s2.highest_stage == 2
                    assert s2.effects[0].effect_kind == "help_request"

                # 6. Stage 3 skips missing partner_alert grant; Stage 4 emits pending_intent
                async with scoped(db, doer_actor, "interventions.eval", doer_id) as session:
                    s3 = await evaluate_snapshot(
                        session,
                        snapshot=EvaluateSnapshotIn(
                            doer_id=doer_id,
                            circle_id=circle_id,
                            contract_id=contract_id,
                            helper_id=helper_id,
                            app_package="com.example.video",
                            local_date=today,
                            revision=5,
                            observed_minutes=65,
                            coverage="COMPLETE",
                            as_of=t0 + timedelta(minutes=20),
                            is_synthetic_test=True,
                        ),
                        now=t0 + timedelta(minutes=20),
                    )
                    assert s3.highest_stage == 3
                    assert s3.effects[0].status == "skipped_no_grant"

                # 7. Dismiss episode suppresses Stage 4
                r_dis = await cli.post(f"/v1/episodes/{ep_id}/dismiss", headers=doer_hdr)
                assert r_dis.status_code == 200

                async with scoped(db, doer_actor, "interventions.eval", doer_id) as session:
                    after_dis = await evaluate_snapshot(
                        session,
                        snapshot=EvaluateSnapshotIn(
                            doer_id=doer_id,
                            circle_id=circle_id,
                            contract_id=contract_id,
                            helper_id=helper_id,
                            app_package="com.example.video",
                            local_date=today,
                            revision=6,
                            observed_minutes=65,
                            coverage="COMPLETE",
                            as_of=t0 + timedelta(minutes=30),
                            is_synthetic_test=True,
                        ),
                        now=t0 + timedelta(minutes=30),
                    )
                    assert after_dis.dismissed is True
                    assert after_dis.effects == []

                # 8. Concurrent revisions, late sync, and revocation racing thresholds
                r_rules2 = await cli.put(
                    "/v1/me/intervention-rules",
                    json={
                        "rules": [
                            {"app_package": "com.example.video", "daily_budget_minutes": 30},
                            {"app_package": "com.example.social", "daily_budget_minutes": 30},
                        ]
                    },
                    headers=doer_hdr,
                )
                assert r_rules2.status_code == 200

                t1 = t0 + timedelta(hours=1)

                async def _eval_social(
                    rev: int,
                    *,
                    minutes: int = 65,
                    as_of: datetime | None = None,
                    at: datetime | None = None,
                    coverage: str = "COMPLETE",
                ) -> object:
                    eval_now = at or t1
                    async with scoped(db, doer_actor, "interventions.eval", doer_id) as sess:
                        return await evaluate_snapshot(
                            sess,
                            snapshot=EvaluateSnapshotIn(
                                doer_id=doer_id,
                                circle_id=circle_id,
                                contract_id=contract_id,
                                helper_id=helper_id,
                                app_package="com.example.social",
                                local_date=today,
                                revision=rev,
                                observed_minutes=minutes,
                                coverage=coverage,  # type: ignore[arg-type]
                                as_of=as_of or eval_now,
                                is_synthetic_test=True,
                            ),
                            now=eval_now,
                        )

                # 8a. 5 concurrent revisions crossing all thresholds emit ONLY Stage 1
                race_results = await asyncio.gather(*(_eval_social(rev) for rev in range(1, 6)))
                emitted_race = [
                    eff
                    for res in race_results
                    for eff in res.effects  # type: ignore[attr-defined]
                ]
                assert len(emitted_race) == 1
                assert emitted_race[0].stage == 1
                assert emitted_race[0].effect_kind == "reminder"
                assert emitted_race[0].status == "emitted"
                ep2_ids = {res.episode_id for res in race_results}  # type: ignore[attr-defined]
                assert len(ep2_ids) == 1
                ep2_id = next(iter(ep2_ids))
                assert ep2_id is not None

                # 8b. Late out-of-order revision, stale observation, and UNKNOWN coverage no-op
                late_out = await _eval_social(4, minutes=90, at=t1 + timedelta(minutes=15))
                assert late_out.highest_stage == 1  # type: ignore[attr-defined]
                assert late_out.effects == []  # type: ignore[attr-defined]

                stale_out2 = await _eval_social(
                    6,
                    minutes=90,
                    as_of=t1 - timedelta(minutes=20),
                    at=t1 + timedelta(minutes=15),
                )
                assert stale_out2.effects == []  # type: ignore[attr-defined]

                unk_out = await _eval_social(
                    7, minutes=90, coverage="UNKNOWN", at=t1 + timedelta(minutes=15)
                )
                assert unk_out.effects == []  # type: ignore[attr-defined]

                # 8c. Concurrent Stage 2 evaluation racing nudge scope revocation
                def _revoke_scope(scope_name: str) -> None:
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
                            "UPDATE consent.contract_scopes SET enabled = false "
                            "WHERE contract_id = %s AND scope = %s",
                            (contract_id, scope_name),
                        )

                s2_race, _ = await asyncio.gather(
                    _eval_social(8, minutes=65, at=t1 + timedelta(minutes=10)),
                    asyncio.to_thread(_revoke_scope, "nudge"),
                )
                assert s2_race.highest_stage == 2  # type: ignore[attr-defined]
                assert len(s2_race.effects) == 1  # type: ignore[attr-defined]
                assert s2_race.effects[0].effect_kind == "help_request"  # type: ignore[attr-defined]
                assert s2_race.effects[0].status in (  # type: ignore[attr-defined]
                    "emitted",
                    "skipped_no_grant",
                )
                s2_status = s2_race.effects[0].status  # type: ignore[attr-defined]

                # 8d. Revoke timeout scope before Stage 4 -> Stage 3 & Stage 4 both skipped
                await asyncio.to_thread(_revoke_scope, "timeout")
                s3_rev = await _eval_social(9, minutes=65, at=t1 + timedelta(minutes=20))
                assert s3_rev.highest_stage == 3  # type: ignore[attr-defined]
                assert len(s3_rev.effects) == 1  # type: ignore[attr-defined]
                assert s3_rev.effects[0].status == "skipped_no_grant"  # type: ignore[attr-defined]

                s4_rev = await _eval_social(10, minutes=65, at=t1 + timedelta(minutes=30))
                assert s4_rev.highest_stage == 4  # type: ignore[attr-defined]
                assert len(s4_rev.effects) == 1  # type: ignore[attr-defined]
                assert s4_rev.effects[0].status == "skipped_no_grant"  # type: ignore[attr-defined]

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
                    owner_conn.execute("SELECT set_config('rise.scope', 'worker:verify', true)")
                    ep2_row = owner_conn.execute(
                        "SELECT highest_stage, last_revision "
                        "FROM interventions.episodes WHERE id = %s",
                        (ep2_id,),
                    ).fetchone()
                    assert ep2_row == (4, 10)
                    fx_rows = owner_conn.execute(
                        "SELECT stage, effect_kind, status "
                        "FROM interventions.stage_effects "
                        "WHERE episode_id = %s ORDER BY stage ASC",
                        (ep2_id,),
                    ).fetchall()
                    assert fx_rows == [
                        (1, "reminder", "emitted"),
                        (2, "help_request", s2_status),
                        (3, "partner_alert", "skipped_no_grant"),
                        (4, "timeout_intent", "skipped_no_grant"),
                    ]
