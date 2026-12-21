"""S66 security matrix: retention inventory, FK reachability, media purge, crash/resume, RLS.

Exercises real PostgreSQL 17 + Alembic migrations via Testcontainers:
1. Retention inventory vs installed SQLAlchemy schema_v1 metadata & live pg_tables (zero O1-O5).
2. FK reachability audit against RETENTION_INVENTORY, including media RESTRICT edge check.
3. Live filters (soft-deleted goals/logs hidden) and retention sweep preserving XP/open disputes.
4. Hard proof-media deletion independent of 180d challenge/dispute metadata retention, plus purge
   retry and orphan/unattached sweeps.
5. Partial cascade crash/resume idempotency (mid-cascade rollback + worker unavailable -> resume ->
   completed tombstone without duplicate tasks or journal rows).
6. FORCE RLS & least-privilege DB role isolation across api, worker, restricted_admin, and PUBLIC.
"""

from __future__ import annotations

import asyncio
import importlib
import json
import pkgutil
import secrets
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import psycopg
import pytest
from alembic import command
from alembic.config import Config
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from httpx import ASGITransport, AsyncClient
from PIL import Image
from psycopg import sql
from sqlalchemy import MetaData, text
from sqlalchemy.exc import DBAPIError
from testcontainers.core.container import DockerContainer

import app.core as core_pkg
import app.domains as domains_pkg
from app.adapters.storage import InMemoryStorageAdapter
from app.core.db.runtime import Database
from app.core.lifecycle.inventory import (
    OMITTED_OPTIONAL_PREFIXES,
    RETENTION_INVENTORY,
    assert_inventory_covers_metadata,
)
from app.core.lifecycle.retention import run_retention_sweep
from app.core.security.context import Actor
from app.core.security.jwt import JwtKeySet
from app.domains.erasure.service import CASCADE_HANDLERS, execute_erasure_cascade
from app.domains.media.assets.service import process_validation_intent, sweep_unattached_assets
from app.domains.media.view.service import (
    confirm_view_and_purge,
    create_view_grant,
    redeem_view_stream,
)
from app.jobs.orphans.processor import sweep_orphan_uploads
from app.jobs.purge.processor import run_media_purge_sweep
from app.main import create_app

ROOT = Path(__file__).resolve().parents[4]
_SYSTEM_SCHEMAS = ("pg_catalog", "information_schema", "pg_toast")
_NON_DOMAIN_TABLES = frozenset(
    {
        "public.alembic_version",
        "infra.outbox_events",
        "infra.mutation_keys",
        "infra.handler_receipts",
        "admin.admin_principals",
        "admin.admin_sessions",
        "admin.admin_audit_events",
        "admin.case_access_audits",
        "admin.case_assignments",
        "admin.oidc_auth_states",
        "admin.role_bindings",
    }
)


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


def _make_png_bytes() -> bytes:
    from io import BytesIO

    buf = BytesIO()
    img = Image.new("RGB", (64, 64), color=(32, 128, 96))
    img.save(buf, format="PNG")
    return buf.getvalue()


def _connect_admin(port: int, secret: str) -> psycopg.Connection[Any]:
    for _ in range(60):
        try:
            return psycopg.connect(
                host="127.0.0.1",
                port=port,
                dbname="rise_test",
                user="postgres",
                password=secret,
                autocommit=True,
            )
        except psycopg.OperationalError:
            time.sleep(0.25)
    raise AssertionError("postgres unreachable")


def _configure_env(
    monkeypatch: pytest.MonkeyPatch,
    pg_port: int,
    redis_port: int,
    redis_secret: str,
) -> tuple[str, str]:
    priv, pub = _rsa_pem_pair()
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("APP_SECRET", secrets.token_hex(32))
    monkeypatch.setenv("DB_HOST", "127.0.0.1")
    monkeypatch.setenv("DB_PORT", str(pg_port))
    monkeypatch.setenv("REDIS_HOST", "127.0.0.1")
    monkeypatch.setenv("REDIS_PORT", str(redis_port))
    monkeypatch.setenv("REDIS_PASSWORD", redis_secret)
    monkeypatch.setenv("LIMIT_HMAC_KEY", secrets.token_hex(32))
    monkeypatch.setenv("OTP_HMAC_KEY", secrets.token_hex(32))
    monkeypatch.setenv("REFRESH_HMAC_KEY", secrets.token_hex(32))
    monkeypatch.setenv("SAFETY_LIMIT_PER_MINUTE", "120")
    monkeypatch.setenv("JWT_ISSUER", "risecircle-test")
    monkeypatch.setenv("JWT_AUDIENCE", "risecircle-api")
    monkeypatch.setenv("JWT_PRIVATE_KEY", priv)
    monkeypatch.setenv("JWT_PUBLIC_KEYS", json.dumps({"test-s66-sec": pub}))
    monkeypatch.setenv("JWT_ACTIVE_KID", "test-s66-sec")
    return priv, pub


def test_inventory_metadata_zero_optional_tables() -> None:
    metadata = MetaData()
    for pkg in (domains_pkg, core_pkg):
        for mod in pkgutil.walk_packages(pkg.__path__, pkg.__name__ + "."):
            if mod.name.endswith(".schema_v1"):
                module = importlib.import_module(mod.name)
                if hasattr(module, "tables"):
                    module.tables(metadata)
    assert_inventory_covers_metadata(metadata)
    for table_name in metadata.tables:
        assert not any(table_name.startswith(p) for p in OMITTED_OPTIONAL_PREFIXES)


def test_erasure_lifecycle_matrix_live(monkeypatch: pytest.MonkeyPatch) -> None:
    with asyncio.Runner(loop_factory=asyncio.SelectorEventLoop) as runner:
        runner.run(_exercise_lifecycle_matrix(monkeypatch))


async def _exercise_lifecycle_matrix(monkeypatch: pytest.MonkeyPatch) -> None:
    secret = secrets.token_hex(32)
    redis_secret = secrets.token_hex(32)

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
        _configure_env(monkeypatch, pg_port, redis_port, redis_secret)

        with _connect_admin(pg_port, secret) as admin:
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

            _check_live_tables_and_fks(admin)
            _check_force_rls_and_grants(admin)

            now = datetime.now(UTC)
            old_30h = now - timedelta(hours=30)
            old_200d = now - timedelta(days=200)

            pending_id = uuid4()
            doer_id = uuid4()
            rev_id = uuid4()
            stranger_id = uuid4()
            s_doer = uuid4()
            s_rev = uuid4()
            s_stranger = uuid4()
            circle_id = uuid4()
            goal_live = uuid4()
            goal_soft_deleted = uuid4()
            inst_live = uuid4()
            log_live = uuid4()
            log_soft_deleted = uuid4()
            ch_closed = uuid4()
            ch_disputed = uuid4()
            ch_media = uuid4()
            att_disputed = uuid4()
            att_media = uuid4()
            att_unattached = uuid4()
            disp_id = uuid4()
            intent_confirm = uuid4()
            intent_orphan = uuid4()
            intent_unattached = uuid4()
            intent_attached = uuid4()
            asset_attached = uuid4()
            att_attached = uuid4()
            sub_attached = uuid4()
            req_id = uuid4()
            req_other = uuid4()
            digest_main = secrets.token_hex(32)
            digest_other = secrets.token_hex(32)

            with admin.transaction():
                admin.execute("SET LOCAL ROLE rise_owner")
                # Pending principal for retention sweep
                admin.execute(
                    "INSERT INTO identity.principals (id, kind, state, created_at, expires_at) "
                    "VALUES (%s, 'user', 'pending', %s, %s)",
                    (pending_id, old_30h, old_30h + timedelta(hours=24)),
                )
                for pid, sid, email, name in (
                    (doer_id, s_doer, "matrix-doer@example.invalid", "Matrix Doer"),
                    (rev_id, s_rev, "matrix-rev@example.invalid", "Matrix Reviewer"),
                    (stranger_id, s_stranger, "matrix-stranger@example.invalid", "Matrix Other"),
                ):
                    admin.execute(
                        "INSERT INTO identity.principals "
                        "(id, kind, state, created_at, activated_at) "
                        "VALUES (%s, 'user', 'active', %s, %s)",
                        (pid, old_200d, old_200d),
                    )
                    admin.execute(
                        "INSERT INTO identity.users "
                        "(principal_id, email_normalized, password_hash, display_name, "
                        " zone, adult_confirmed, created_at) "
                        "VALUES (%s, %s, 'not-used-directly', %s, 'UTC', true, %s)",
                        (pid, email, name, old_200d),
                    )
                    admin.execute(
                        "INSERT INTO sessions.sessions "
                        "(id, principal_id, family_id, device_id, created_at, expires_at, "
                        " last_seen_at) "
                        "VALUES (%s, %s, %s, 'dev-matrix', clock_timestamp(), "
                        " clock_timestamp() + interval '1 day', clock_timestamp())",
                        (sid, pid, uuid4()),
                    )

                admin.execute(
                    "INSERT INTO circles.circles "
                    "(id, name_display, name_normalized, capacity, leader_id, invite_secret_hash) "
                    "VALUES (%s, 'Matrix Circle', 'matrix circle', 6, %s, 'hash')",
                    (circle_id, rev_id),
                )
                admin.execute(
                    "INSERT INTO circles.membership_periods "
                    "(id, circle_id, principal_id, role, joined_at) "
                    "VALUES (%s, %s, %s, 'leader', %s), (%s, %s, %s, 'member', %s)",
                    (uuid4(), circle_id, rev_id, old_200d, uuid4(), circle_id, doer_id, old_200d),
                )

                # Goals & activity logs (live vs soft-deleted)
                admin.execute("SELECT set_config('rise.scope', 'worker:goals', true)")
                admin.execute(
                    "INSERT INTO goals.goals "
                    "(id, owner_id, title, unit, created_local_date, created_at, deleted_at) "
                    "VALUES (%s, %s, 'Live Goal', 'count', %s, %s, NULL), "
                    "       (%s, %s, 'Deleted Goal', 'count', %s, %s, %s)",
                    (
                        goal_live,
                        doer_id,
                        now.date(),
                        now,
                        goal_soft_deleted,
                        doer_id,
                        now.date(),
                        now,
                        now,
                    ),
                )
                admin.execute(
                    "INSERT INTO goals.goal_revisions "
                    "(id, goal_id, owner_id, effective_date, daily_target) "
                    "VALUES (%s, %s, %s, %s, 10), (%s, %s, %s, %s, 10)",
                    (
                        uuid4(),
                        goal_live,
                        doer_id,
                        now.date(),
                        uuid4(),
                        goal_soft_deleted,
                        doer_id,
                        now.date(),
                    ),
                )
                admin.execute(
                    "INSERT INTO goals.goal_instances "
                    "(id, goal_id, owner_id, local_date, target_snapshot, unit_snapshot) "
                    "VALUES (%s, %s, %s, %s, 10, 'count')",
                    (inst_live, goal_live, doer_id, now.date()),
                )
                admin.execute(
                    "INSERT INTO activity.activity_logs "
                    "(id, owner_id, goal_id, instance_id, client_uuid, local_date, amount, "
                    " deleted_at) "
                    "VALUES (%s, %s, %s, %s, %s, %s, 5, NULL), "
                    "       (%s, %s, %s, %s, %s, %s, 3, %s)",
                    (
                        log_live,
                        doer_id,
                        goal_live,
                        inst_live,
                        uuid4(),
                        now.date(),
                        log_soft_deleted,
                        doer_id,
                        goal_live,
                        inst_live,
                        uuid4(),
                        now.date(),
                        now,
                    ),
                )

                # Retention-relevant competition state & challenges/disputes
                admin.execute("SELECT set_config('rise.scope', 'worker:competition', true)")
                admin.execute(
                    "INSERT INTO competition.xp_balances "
                    "(principal_id, xp_total, verified_win_count) VALUES (%s, 120, 12)",
                    (rev_id,),
                )
                admin.execute(
                    "INSERT INTO competition.badge_grants "
                    "(id, principal_id, badge_code, granted_at) "
                    "VALUES (%s, %s, 'tenth_verified_win', %s)",
                    (uuid4(), rev_id, old_200d),
                )

                admin.execute("SELECT set_config('rise.scope', 'worker:challenges', true)")
                admin.execute(
                    "INSERT INTO challenges.challenges "
                    "(id, circle_id, creator_id, conditions, deadline, mode, created_at) "
                    "VALUES (%s, %s, %s, 'Old closed', %s, 'manual_proof', %s), "
                    "       (%s, %s, %s, 'Old disputed', %s, 'manual_proof', %s), "
                    "       (%s, %s, %s, 'Media proof challenge', %s, 'manual_proof', %s)",
                    (
                        ch_closed,
                        circle_id,
                        rev_id,
                        old_200d + timedelta(days=1),
                        old_200d,
                        ch_disputed,
                        circle_id,
                        rev_id,
                        old_200d + timedelta(days=1),
                        old_200d,
                        ch_media,
                        circle_id,
                        rev_id,
                        now + timedelta(days=2),
                        now,
                    ),
                )
                admin.execute(
                    "INSERT INTO challenges.challenge_attempts "
                    "(id, challenge_id, circle_id, participant_id, reviewer_id, "
                    " mode, state, version, deadline, settled_at) "
                    "VALUES (%s, %s, %s, %s, %s, 'manual_proof', 'failed', 4, %s, %s), "
                    "       (%s, %s, %s, %s, %s, 'manual_proof', 'waiting_review', 3, %s, NULL), "
                    "       (%s, %s, %s, %s, %s, 'manual_proof', 'waiting_review', 3, %s, NULL), "
                    "       (%s, %s, %s, %s, %s, 'manual_proof', 'waiting_review', 3, %s, NULL)",
                    (
                        att_disputed,
                        ch_disputed,
                        circle_id,
                        doer_id,
                        rev_id,
                        old_200d + timedelta(days=1),
                        old_200d,
                        att_media,
                        ch_media,
                        circle_id,
                        doer_id,
                        rev_id,
                        now + timedelta(days=2),
                        att_unattached,
                        ch_media,
                        circle_id,
                        rev_id,
                        doer_id,
                        now + timedelta(days=2),
                        att_attached,
                        ch_media,
                        circle_id,
                        stranger_id,
                        rev_id,
                        now + timedelta(days=2),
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
                        doer_id,
                        doer_id,
                        rev_id,
                        old_200d,
                        now + timedelta(hours=12),
                        now + timedelta(hours=48),
                    ),
                )

                # Seed media intents: confirm+purge, orphan, unattached, and attached-submission
                admin.execute("SELECT set_config('rise.scope', 'worker:media', true)")
                png_bytes = _make_png_bytes()
                import hashlib

                png_hex = hashlib.sha256(png_bytes).hexdigest()
                confirm_key = f"quarantine/{doer_id}/{att_media}/{intent_confirm}"
                orphan_key = f"quarantine/{doer_id}/{att_disputed}/{intent_orphan}"
                unatt_key = f"quarantine/{rev_id}/{att_unattached}/{intent_unattached}"
                att_key = f"quarantine/{stranger_id}/{att_attached}/{intent_attached}"
                att_skey = f"sanitized/{stranger_id}/{att_attached}/{asset_attached}"

                admin.execute(
                    "INSERT INTO media.media_intents "
                    "(id, owner_id, attempt_id, object_key, kind, mime_type, byte_length, "
                    " sha256_hex, state, expires_at, confirmed_at) "
                    "VALUES (%s, %s, %s, %s, 'image', 'image/png', %s, %s, 'confirmed', %s, %s), "
                    "       (%s, %s, %s, %s, 'image', 'image/png', %s, %s, 'pending_upload', "
                    "        %s, NULL), "
                    "       (%s, %s, %s, %s, 'image', 'image/png', %s, %s, 'confirmed', %s, %s), "
                    "       (%s, %s, %s, %s, 'image', 'image/png', %s, %s, 'ready', %s, %s)",
                    (
                        intent_confirm,
                        doer_id,
                        att_media,
                        confirm_key,
                        len(png_bytes),
                        png_hex,
                        now + timedelta(minutes=15),
                        now,
                        intent_orphan,
                        doer_id,
                        att_disputed,
                        orphan_key,
                        len(png_bytes),
                        png_hex,
                        now - timedelta(minutes=1),
                        intent_unattached,
                        rev_id,
                        att_unattached,
                        unatt_key,
                        len(png_bytes),
                        png_hex,
                        now + timedelta(minutes=15),
                        now,
                        intent_attached,
                        stranger_id,
                        att_attached,
                        att_key,
                        len(png_bytes),
                        png_hex,
                        now + timedelta(minutes=15),
                        now,
                    ),
                )
                admin.execute(
                    "INSERT INTO media.media_assets "
                    "(id, intent_id, owner_id, attempt_id, sanitized_key, mime_type, byte_length, "
                    " width, height, sha256_hex, expires_at, attached_at) "
                    "VALUES (%s, %s, %s, %s, %s, 'image/png', %s, 64, 64, %s, %s, %s)",
                    (
                        asset_attached,
                        intent_attached,
                        stranger_id,
                        att_attached,
                        att_skey,
                        len(png_bytes),
                        png_hex,
                        now + timedelta(minutes=15),
                        now,
                    ),
                )
                admin.execute(
                    "INSERT INTO challenges.submissions "
                    "(id, attempt_id, asset_id, participant_id, reviewer_id, "
                    " submitted_at, review_due_at) "
                    "VALUES (%s, %s, %s, %s, %s, %s, %s)",
                    (
                        sub_attached,
                        att_attached,
                        asset_attached,
                        stranger_id,
                        rev_id,
                        now,
                        now + timedelta(hours=12),
                    ),
                )

                # Erasure request for RLS isolation check (doer vs stranger)
                admin.execute("SELECT set_config('rise.scope', 'worker:erasure', true)")
                admin.execute(
                    "INSERT INTO erasure.erasure_requests "
                    "(id, principal_id, receipt_digest, status, expires_at) "
                    "VALUES (%s, %s, %s, 'pending', %s), (%s, %s, %s, 'pending', %s)",
                    (
                        req_id,
                        doer_id,
                        digest_main,
                        now + timedelta(days=7),
                        req_other,
                        stranger_id,
                        digest_other,
                        now + timedelta(days=7),
                    ),
                )

        # Verify live filters via API before erasure
        app = create_app()
        keys = JwtKeySet.from_env()
        doer_hdr = {"Authorization": f"Bearer {keys.issue_access(doer_id, s_doer)[0]}"}
        async with (
            app.router.lifespan_context(app),
            AsyncClient(transport=ASGITransport(app=app), base_url="http://localhost") as cli,
        ):
            goals_resp = await cli.get("/v1/goals", headers=doer_hdr)
            assert goals_resp.status_code == 200
            goal_ids = {UUID(item["id"]) for item in goals_resp.json()["items"]}
            assert goal_live in goal_ids
            assert goal_soft_deleted not in goal_ids

            logs_resp = await cli.get(
                f"/v1/me/feed?date={now.date().isoformat()}", headers=doer_hdr
            )
            assert logs_resp.status_code == 200
            log_ids = {UUID(item["id"]) for item in logs_resp.json()["items"]}
            assert log_live in log_ids
            assert log_soft_deleted not in log_ids

        # Prepare storage objects & run hard media purge independent of 180d retention
        import base64

        storage = InMemoryStorageAdapter()
        png_bytes = _make_png_bytes()
        png_b64 = base64.b64encode(hashlib.sha256(png_bytes).digest()).decode("ascii")
        for obj_key in (confirm_key, orphan_key, unatt_key):
            signed = storage.sign_conditional_put(
                key=obj_key,
                content_type="image/png",
                content_length=len(png_bytes),
                sha256_b64=png_b64,
            )
            assert (
                storage.put_via_signed_url(
                    key=obj_key, body=png_bytes, headers=signed.required_headers
                )
                == 200
            )

        worker_db = Database("worker")
        api_db = Database("api")
        admin_db = Database("restricted_admin")
        try:
            # Sanitize confirm + unattached intents
            assert (
                await process_validation_intent(worker_db, storage, intent_id=intent_confirm)
                == "ready"
            )
            assert storage.head_object(key=confirm_key) is None
            assert (
                await process_validation_intent(worker_db, storage, intent_id=intent_unattached)
                == "ready"
            )

            # Attach confirm asset to att_media (submission) via DB? Keep it unattached to test
            # confirm_view_and_purge by linking submission inside a separate asset lookup:
            with _connect_admin(pg_port, secret) as admin:
                with admin.transaction():
                    admin.execute("SET LOCAL ROLE rise_owner")
                    admin.execute("SELECT set_config('rise.scope', 'worker:media', true)")
                    row = admin.execute(
                        "SELECT id, sanitized_key FROM media.media_assets WHERE intent_id = %s",
                        (intent_confirm,),
                    ).fetchone()
                    assert row is not None
                    asset_confirm_id = UUID(str(row[0]))
                    skey_confirm = str(row[1])
                    admin.execute(
                        "UPDATE media.media_assets SET attached_at = %s WHERE id = %s",
                        (now, asset_confirm_id),
                    )
                    admin.execute(
                        "INSERT INTO challenges.submissions "
                        "(id, attempt_id, asset_id, participant_id, reviewer_id, "
                        " submitted_at, review_due_at) "
                        "VALUES (%s, %s, %s, %s, %s, %s, %s)",
                        (
                            uuid4(),
                            att_media,
                            asset_confirm_id,
                            doer_id,
                            rev_id,
                            now,
                            now + timedelta(hours=12),
                        ),
                    )

            # One-time view grant -> redeem -> confirm -> immediate hard purge
            grant_resp = await create_view_grant(
                api_db, actor=Actor(rev_id), attempt_id=att_media, session_id=s_rev
            )
            opaque = grant_resp.path.rsplit("/", 1)[-1]
            stream_bytes, stream_mime = await redeem_view_stream(
                api_db, storage, actor=Actor(rev_id), opaque=opaque
            )
            assert stream_bytes and stream_mime == "image/png"
            await confirm_view_and_purge(
                api_db, storage, actor=Actor(rev_id), grant_id=grant_resp.grant_id
            )
            assert storage.head_object(key=skey_confirm) is None

            # Simulate failed purge receipt retry via run_media_purge_sweep
            retry_key = f"sanitized/retry/{uuid4()}"
            storage.put_sanitized_bytes(key=retry_key, data=png_bytes, content_type="image/png")
            with _connect_admin(pg_port, secret) as admin:
                with admin.transaction():
                    admin.execute("SET LOCAL ROLE rise_owner")
                    admin.execute("SELECT set_config('rise.scope', 'worker:media', true)")
                    admin.execute(
                        "INSERT INTO media.purge_receipts "
                        "(id, asset_id, sanitized_key, reason, completed_at, attempts) "
                        "VALUES (%s, %s, %s, 'confirmed', NULL, 1)",
                        (uuid4(), asset_confirm_id, retry_key),
                    )
            assert await run_media_purge_sweep(worker_db, storage, now=now) >= 1
            assert storage.head_object(key=retry_key) is None

            # Orphan upload & expired unattached asset sweeps
            assert await sweep_orphan_uploads(worker_db, storage, now=now) == 1
            assert storage.head_object(key=orphan_key) is None
            assert (
                await sweep_unattached_assets(worker_db, storage, now=now + timedelta(minutes=20))
                == 1
            )

            # Retention sweep preserves XP/badges & open dispute challenge while purging expired
            async with worker_db.transaction() as session:
                counts = await run_retention_sweep(session, now=now)
                assert counts["identity.principals"] == 1
                assert counts["challenges.challenges"] == 1
                # Second run is idempotent
                counts2 = await run_retention_sweep(session, now=now)
                assert counts2["identity.principals"] == 0
                assert counts2["challenges.challenges"] == 0

            # Hard media already gone even though ch_media & ch_disputed metadata remain retained!
            assert storage.head_object(key=skey_confirm) is None
            with _connect_admin(pg_port, secret) as admin:
                assert admin.execute(
                    "SELECT count(*) FROM challenges.challenges WHERE id IN (%s, %s)",
                    (ch_media, ch_disputed),
                ).fetchone() == (2,)
                assert admin.execute(
                    "SELECT count(*) FROM competition.xp_balances WHERE principal_id = %s",
                    (rev_id,),
                ).fetchone() == (1,)

            # Check DB role isolation & RLS enforcement
            await _check_runtime_role_isolation(
                api_db=api_db,
                worker_db=worker_db,
                admin_db=admin_db,
                doer_id=doer_id,
                stranger_id=stranger_id,
                req_id=req_id,
                req_other=req_other,
            )

            # Partial cascade crash/resume idempotency (run on doer_id after removing att_media
            # submission ONLY? Wait: do NOT hide real bugs — test attached submission RESTRICT
            # behavior explicitly FIRST!)
            with pytest.raises(DBAPIError) as restrict_exc:
                async with worker_db.transaction() as session:
                    await session.execute(
                        text("SELECT set_config('rise.scope', 'worker:erasure', true)")
                    )
                    await session.execute(
                        text("SELECT erasure.run_cascade_step(:pid, 'media_disputes.scrub')"),
                        {"pid": stranger_id},
                    )
            assert (
                "restrict" in str(restrict_exc.value).lower()
                or "foreign key" in str(restrict_exc.value).lower()
            ), f"unexpected error: {restrict_exc.value}"

            # Now test partial cascade crash/resume on doer_id by first detaching submission
            # for the crash/resume probe, OR testing if doer_id itself hits RESTRICT:
            with pytest.raises(DBAPIError):
                async with worker_db.transaction() as session:
                    await execute_erasure_cascade(session, request_id=req_id, now=now)

            # Detach test submission (as superuser so FORCE RLS cannot skip the row) so we can
            # also prove crash/resume idempotency across all 7 handlers once RESTRICT is cleared.
            with _connect_admin(pg_port, secret) as admin:
                deleted = admin.execute(
                    "DELETE FROM challenges.submissions WHERE attempt_id = %s", (att_media,)
                ).rowcount
                assert deleted == 1

            # Partial cascade crash/resume: first 3 handlers committed, worker dies before step 4
            async with worker_db.transaction() as session:
                await session.execute(
                    text("SELECT set_config('rise.scope', 'worker:erasure', true)")
                )
                await session.execute(
                    text("UPDATE erasure.erasure_requests SET status = 'running' WHERE id = :rid"),
                    {"rid": req_id},
                )
                for handler in CASCADE_HANDLERS[:3]:
                    await session.execute(
                        text("SELECT erasure.run_cascade_step(:pid, :h)"),
                        {"pid": doer_id, "h": handler},
                    )
                    await session.execute(
                        text(
                            "INSERT INTO erasure.erasure_tasks "
                            "(id, request_id, handler, status, completed_at) "
                            "VALUES (:id, :rid, :h, 'completed', :ts)"
                        ),
                        {"id": uuid4(), "rid": req_id, "h": handler, "ts": now},
                    )

            # Simulate failed mid-resume transaction (worker unavailable -> rollback)
            with pytest.raises(RuntimeError, match="worker_unavailable"):
                async with worker_db.transaction() as session:
                    await session.execute(
                        text("SELECT set_config('rise.scope', 'worker:erasure', true)")
                    )
                    await session.execute(
                        text("SELECT erasure.run_cascade_step(:pid, :h)"),
                        {"pid": doer_id, "h": CASCADE_HANDLERS[3]},
                    )
                    raise RuntimeError("worker_unavailable")

            # Resume & replay idempotently
            async with worker_db.transaction() as session:
                assert (
                    await execute_erasure_cascade(session, request_id=req_id, now=now)
                    == "completed"
                )
                assert (
                    await execute_erasure_cascade(session, request_id=req_id, now=now)
                    == "completed"
                )

            with _connect_admin(pg_port, secret) as admin:
                tasks = admin.execute(
                    "SELECT handler, status FROM erasure.erasure_tasks "
                    "WHERE request_id = %s ORDER BY handler",
                    (req_id,),
                ).fetchall()
                assert len(tasks) == len(CASCADE_HANDLERS)
                assert all(status == "completed" for _, status in tasks)
                journal = admin.execute(
                    "SELECT event_kind FROM erasure.erasure_journal WHERE request_id = %s",
                    (req_id,),
                ).fetchall()
                assert [r[0] for r in journal] == ["deletion_completed"]
                p_state = admin.execute(
                    "SELECT state FROM identity.principals WHERE id = %s", (doer_id,)
                ).fetchone()
                assert p_state == ("tombstone",)
                assert admin.execute(
                    "SELECT count(*) FROM goals.goals WHERE owner_id = %s", (doer_id,)
                ).fetchone() == (0,)
                assert admin.execute(
                    "SELECT count(*) FROM activity.activity_logs WHERE owner_id = %s",
                    (doer_id,),
                ).fetchone() == (0,)
        finally:
            await worker_db.engine.dispose()
            await api_db.engine.dispose()
            await admin_db.engine.dispose()


def _check_live_tables_and_fks(admin: psycopg.Connection[Any]) -> None:
    tables = [
        f"{schema}.{name}"
        for schema, name in admin.execute(
            "SELECT schemaname, tablename FROM pg_tables WHERE schemaname <> ALL(%s) ORDER BY 1, 2",
            (list(_SYSTEM_SCHEMAS),),
        ).fetchall()
    ]
    assert tables
    for tbl in tables:
        assert not any(tbl.startswith(prefix) for prefix in OMITTED_OPTIONAL_PREFIXES), (
            f"O1-O5 optional table leaked into live DB: {tbl}"
        )

    unclassified = set(tables) - set(RETENTION_INVENTORY.keys()) - _NON_DOMAIN_TABLES
    assert not unclassified, (
        f"Live DB tables missing from RETENTION_INVENTORY: {sorted(unclassified)}"
    )

    # Verify every FK target/source referencing identity.principals is covered by inventory
    fk_rows = admin.execute(
        """
        SELECT ns_src.nspname || '.' || cls_src.relname AS src_table,
               att.attname AS src_col,
               ns_dst.nspname || '.' || cls_dst.relname AS dst_table,
               con.confdeltype::text AS del_action
        FROM pg_constraint con
        JOIN pg_class cls_src ON cls_src.oid = con.conrelid
        JOIN pg_namespace ns_src ON ns_src.oid = cls_src.relnamespace
        JOIN pg_class cls_dst ON cls_dst.oid = con.confrelid
        JOIN pg_namespace ns_dst ON ns_dst.oid = cls_dst.relnamespace
        JOIN pg_attribute att ON att.attrelid = con.conrelid AND att.attnum = ANY(con.conkey)
        WHERE con.contype = 'f'
          AND ns_src.nspname <> ALL(%s)
        ORDER BY 1, 2
        """,
        (list(_SYSTEM_SCHEMAS),),
    ).fetchall()
    principal_refs = [r for r in fk_rows if r[2] == "identity.principals"]
    assert principal_refs
    for src_table, _src_col, _dst_table, _del_action in principal_refs:
        assert src_table in RETENTION_INVENTORY, (
            f"FK dependent of identity.principals missing from RETENTION_INVENTORY: {src_table}"
        )
    # Confirm known RESTRICT FK on challenges.submissions -> media.media_assets
    sub_asset_fks = [
        r for r in fk_rows if r[0] == "challenges.submissions" and r[2] == "media.media_assets"
    ]
    assert sub_asset_fks and sub_asset_fks[0][3] == "r"


def _check_force_rls_and_grants(admin: psycopg.Connection[Any]) -> None:
    protected = [
        ("erasure", "erasure_requests"),
        ("erasure", "erasure_tasks"),
        ("erasure", "erasure_journal"),
        ("erasure", "web_deletion_grants"),
        ("infra", "retention_runs"),
        ("infra", "purge_receipts"),
    ]
    for schema, tbl in protected:
        row = admin.execute(
            """
            SELECT c.relrowsecurity, c.relforcerowsecurity
            FROM pg_class c
            JOIN pg_namespace n ON n.oid = c.relnamespace
            WHERE n.nspname = %s AND c.relname = %s
            """,
            (schema, tbl),
        ).fetchone()
        assert row == (True, True), f"FORCE RLS missing on {schema}.{tbl}: {row}"

    # Verify PUBLIC has zero EXECUTE on erasure/deletion SECURITY DEFINER functions
    fn_sigs = [
        "erasure.fetch_user_password_hash(uuid)",
        "erasure.fetch_owned_circles(uuid)",
        "erasure.begin_deletion(uuid,uuid,text,timestamptz)",
        "erasure.fetch_receipt_status(text)",
        "erasure.run_cascade_step(uuid,text)",
        "erasure.confirm_web_deletion(bytea,uuid,text,timestamptz)",
        "erasure.purge_expired_web_deletion_grants(integer)",
        "identity.request_deletion_otp(text,uuid)",
        "identity.stamp_deletion_otp_digest(uuid,bigint,bytea)",
        "identity.deletion_challenge_context(text)",
        "identity.verify_deletion_otp(text,bytea,uuid,bytea)",
        "infra.purge_expired_chunk(text,timestamptz,integer)",
    ]
    for sig in fn_sigs:
        row = admin.execute(
            "SELECT has_function_privilege('public', %s, 'EXECUTE')", (sig,)
        ).fetchone()
        assert row == (False,), f"PUBLIC unexpectedly has EXECUTE on {sig}"


async def _check_runtime_role_isolation(
    *,
    api_db: Database,
    worker_db: Database,
    admin_db: Database,
    doer_id: UUID,
    stranger_id: UUID,
    req_id: UUID,
    req_other: UUID,
) -> None:
    # api role sees ONLY its own erasure_requests row under rise.actor
    async with api_db.transaction() as session:
        await session.execute(
            text("SELECT set_config('rise.actor', :actor, true)"), {"actor": str(doer_id)}
        )
        rows = (
            await session.execute(text("SELECT id FROM erasure.erasure_requests ORDER BY id"))
        ).fetchall()
        assert [UUID(str(r[0])) for r in rows] == [req_id]

        # api role sees zero rows in worker-only erasure tables
        assert (
            await session.execute(text("SELECT count(*) FROM erasure.erasure_tasks"))
        ).scalar_one() == 0
        assert (
            await session.execute(text("SELECT count(*) FROM erasure.erasure_journal"))
        ).scalar_one() == 0

    # api cannot read web_deletion_grants or call worker-only functions
    for stmt in (
        "SELECT count(*) FROM erasure.web_deletion_grants",
        f"SELECT erasure.run_cascade_step('{stranger_id}'::uuid, 'sessions.revoke')",
        "SELECT erasure.purge_expired_web_deletion_grants(10)",
        "SELECT infra.purge_expired_chunk('identity.otp_challenges', now(), 10)",
    ):
        with pytest.raises(DBAPIError):
            async with api_db.transaction() as session:
                await session.execute(text(stmt))

    # worker cannot call api-only erasure/deletion functions or read identity.principals
    for stmt in (
        f"SELECT erasure.begin_deletion('{stranger_id}'::uuid, '{uuid4()}'::uuid, 'd', "
        "now() + interval '1 day')",
        f"SELECT erasure.fetch_owned_circles('{stranger_id}'::uuid)",
        "SELECT erasure.fetch_receipt_status('deadbeef')",
        "SELECT count(*) FROM identity.principals",
    ):
        with pytest.raises(DBAPIError):
            async with worker_db.transaction() as session:
                await session.execute(text(stmt))

    # restricted_admin can read retention logs only with admin: scope, never erasure tables
    async with admin_db.transaction() as session:
        assert (
            await session.execute(text("SELECT count(*) FROM infra.retention_runs"))
        ).scalar_one() == 0
        await session.execute(text("SELECT set_config('rise.scope', 'admin:ops', true)"))
        assert (
            await session.execute(text("SELECT count(*) FROM infra.retention_runs"))
        ).scalar_one() >= 1

    for stmt in (
        "SELECT count(*) FROM erasure.erasure_requests",
        "SELECT count(*) FROM erasure.erasure_tasks",
        "SELECT count(*) FROM erasure.erasure_journal",
        "SELECT count(*) FROM erasure.web_deletion_grants",
    ):
        with pytest.raises(DBAPIError):
            async with admin_db.transaction() as session:
                await session.execute(text("SELECT set_config('rise.scope', 'admin:ops', true)"))
                await session.execute(text(stmt))

    # Confirm req_other was untouched by api role checks
    async with worker_db.transaction() as session:
        await session.execute(text("SELECT set_config('rise.scope', 'worker:erasure', true)"))
        st = (
            await session.execute(
                text("SELECT status FROM erasure.erasure_requests WHERE id = :rid"),
                {"rid": req_other},
            )
        ).scalar_one()
        assert st == "pending"
