"""S66 cross-domain privacy & erasure checkpoint (real Postgres 17 + Redis + FastAPI).

Honest offline-device limitation disclosure:
- Server-side erasure revokes sessions, refresh tokens, push device bindings, and scrubs backend
  stores immediately/via idempotent cascade, preventing any further sync or API access on reconnect.
- It CANNOT remotely wipe data already persisted on an offline Android device (Room `risecircle.db`,
  encrypted refresh vault, WorkManager jobs, cached proof frames, or OS notification tray) until
  that device next connects and receives auth revocation / tombstone refresh, or the user clears
  app data / uninstalls.
- Local backend checkpoints use `InMemoryStorageAdapter` (real S3/R2 bucket lifecycle/purge checks
  remain gated by pre-production S46/S49 verification) and do NOT execute Android UI/device drills.
"""
# ruff: noqa: S101

from __future__ import annotations

import asyncio
import hashlib
import json
import re
import secrets
import time
from datetime import UTC, datetime, timedelta
from io import BytesIO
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
from sqlalchemy import text
from testcontainers.core.container import DockerContainer

from app.core.db.runtime import Database
from app.core.outbox.events import Event
from app.core.security.jwt import JwtKeySet
from app.domains.competition.credits.service import reconcile_day
from app.domains.devices.security import encrypt_token
from app.domains.erasure.service import execute_erasure_cascade
from app.domains.identity.security import hash_password
from app.domains.notifications.registry import dispatch_event_to_inbox
from app.jobs.email.otp import make_deletion_otp_deliver
from app.jobs.push.processor import push_delivery_effect
from app.main import create_app

ROOT = Path(__file__).resolve().parents[3]

OFFLINE_DEVICE_LIMITATION = (
    "Server-side erasure cannot remotely wipe an offline Android device's local Room DB, "
    "refresh vault, WorkManager jobs, cached images, or notification tray until reconnect."
)

CANARY_EMAIL = "canary-s66-erase@example.com"
CANARY_DISPLAY = "Canary Erase User 66"
CANARY_CHAT = "canary-private-chat-marker-66"
CANARY_GOAL = "Canary Private Goal 66"
CANARY_DISPUTE = "canary-dispute-statement-66"
CANARY_RITUAL = "Canary Morning Ritual 66"
CANARY_TOKENS = (
    CANARY_EMAIL,
    CANARY_DISPLAY,
    CANARY_CHAT,
    CANARY_GOAL,
    CANARY_DISPUTE,
    CANARY_RITUAL,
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


class _CaptureMail:
    def __init__(self) -> None:
        self.sent: list[tuple[str, str, str]] = []

    async def send_otp(self, recipient: str, code: str, purpose: str) -> None:
        self.sent.append((recipient, code, purpose))


def _extract_input(html: str, name: str) -> str:
    match = re.search(rf'name="{re.escape(name)}"\s+value="([^"]+)"', html)
    assert match is not None, f"missing input {name}"
    return match.group(1)


def _extract_receipt(html: str) -> str:
    match = re.search(r"<p><code>([A-Za-z0-9_-]{16,128})</code></p>", html)
    assert match is not None, "missing receipt token in HTML"
    return match.group(1)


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


def _png_sha() -> tuple[bytes, str]:
    buf = BytesIO()
    Image.new("RGB", (32, 32), color=(16, 64, 128)).save(buf, format="PNG")
    raw = buf.getvalue()
    return raw, hashlib.sha256(raw).hexdigest()


def test_privacy_erasure_checkpoint_live(monkeypatch: pytest.MonkeyPatch) -> None:
    with asyncio.Runner(loop_factory=asyncio.SelectorEventLoop) as runner:
        runner.run(_exercise_privacy_checkpoint(monkeypatch))


async def _exercise_privacy_checkpoint(monkeypatch: pytest.MonkeyPatch) -> None:
    assert "offline Android device" in OFFLINE_DEVICE_LIMITATION
    priv, pub = _rsa_pem_pair()
    secret = secrets.token_hex(32)
    redis_secret = secrets.token_hex(32)
    pw_plain = secrets.token_urlsafe(18)

    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("APP_SECRET", secrets.token_hex(32))
    monkeypatch.setenv("DB_HOST", "127.0.0.1")
    monkeypatch.setenv("REDIS_HOST", "127.0.0.1")
    monkeypatch.setenv("REDIS_PASSWORD", redis_secret)
    monkeypatch.setenv("LIMIT_HMAC_KEY", secrets.token_hex(32))
    monkeypatch.setenv("OTP_HMAC_KEY", secrets.token_hex(32))
    monkeypatch.setenv("REFRESH_HMAC_KEY", secrets.token_hex(32))
    monkeypatch.setenv("TOKEN_ENC_KEY", secrets.token_hex(32))
    monkeypatch.setenv("SAFETY_LIMIT_PER_MINUTE", "120")
    monkeypatch.setenv("JWT_ISSUER", "risecircle-test")
    monkeypatch.setenv("JWT_AUDIENCE", "risecircle-api")
    monkeypatch.setenv("JWT_PRIVATE_KEY", priv)
    monkeypatch.setenv("JWT_PUBLIC_KEYS", json.dumps({"test-s66": pub}))
    monkeypatch.setenv("JWT_ACTIVE_KID", "test-s66")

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

        now = datetime.now(UTC)
        today = now.date()
        week_start = today - timedelta(days=today.weekday())
        pw_hash = await hash_password(pw_plain)
        raw_png, png_hex = _png_sha()

        # Multi-user actors: leader, doer (erasure target), helper, reviewer, web_doer
        leader_id, doer_id, helper_id, reviewer_id, web_doer_id = (uuid4() for _ in range(5))
        s_leader, s_doer, s_helper, s_reviewer, s_web = (uuid4() for _ in range(5))

        main_circle = uuid4()
        transfer_circle = uuid4()
        solo_circle = uuid4()

        goal_id = uuid4()
        inst_id = uuid4()
        log_id = uuid4()
        doer_msg_id = uuid4()
        helper_msg_id = uuid4()
        contract_id = uuid4()
        challenge_id = uuid4()
        att_doer = uuid4()
        att_win = uuid4()
        att_other = uuid4()
        dispute_id = uuid4()
        media_intent_id = uuid4()
        media_asset_other = uuid4()
        media_intent_other = uuid4()
        view_grant_id = uuid4()
        team_id = uuid4()
        roster_id = uuid4()
        week_id = uuid4()
        ritual_id = uuid4()
        occ_id = uuid4()
        usage_src_id = uuid4()
        usage_day_id = uuid4()
        episode_id = uuid4()
        pending_chat_event = uuid4()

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

            with admin.transaction():
                admin.execute("SET LOCAL ROLE rise_owner")
                users = (
                    (leader_id, s_leader, "leader-s66@example.com", "Circle Leader"),
                    (doer_id, s_doer, CANARY_EMAIL, CANARY_DISPLAY),
                    (helper_id, s_helper, "helper-s66@example.com", "Circle Helper"),
                    (reviewer_id, s_reviewer, "reviewer-s66@example.com", "Proof Reviewer"),
                    (web_doer_id, s_web, "web-erase-s66@example.com", "Web Erase User"),
                )
                for pid, sid, email, name in users:
                    admin.execute(
                        "INSERT INTO identity.principals "
                        "(id, kind, state, created_at, activated_at) "
                        "VALUES (%s, 'user', 'active', %s, %s)",
                        (pid, now, now),
                    )
                    admin.execute(
                        "INSERT INTO identity.users "
                        "(principal_id, email_normalized, password_hash, display_name, "
                        " zone, adult_confirmed, created_at) "
                        "VALUES (%s, %s, %s, %s, 'UTC', true, %s)",
                        (pid, email, pw_hash, name, now),
                    )
                    admin.execute(
                        "INSERT INTO identity.terms_acceptances "
                        "(id, principal_id, terms_version, accepted_at) "
                        "VALUES (%s, %s, 'v1.0', %s)",
                        (uuid4(), pid, now),
                    )
                    admin.execute(
                        "INSERT INTO sessions.sessions "
                        "(id, principal_id, family_id, device_id, created_at, expires_at, "
                        " last_seen_at) "
                        "VALUES (%s, %s, %s, 'dev-s66', clock_timestamp(), "
                        " clock_timestamp() + interval '1 day', clock_timestamp())",
                        (sid, pid, uuid4()),
                    )
                    admin.execute(
                        "INSERT INTO profile.zone_periods "
                        "(id, principal_id, zone, effective_from, week_key) "
                        "VALUES (%s, %s, 'UTC', %s, %s)",
                        (uuid4(), pid, now - timedelta(days=2), week_start.isoformat()),
                    )

                # Reset grant & OTP challenge for doer
                admin.execute(
                    "INSERT INTO identity.reset_grants "
                    "(id, principal_id, grant_digest, created_at, expires_at) "
                    "VALUES (%s, %s, %s, clock_timestamp(), clock_timestamp() + interval '4 min')",
                    (uuid4(), doer_id, secrets.token_bytes(32)),
                )
                admin.execute(
                    "INSERT INTO identity.otp_challenges "
                    "(id, principal_id, purpose, generation, code_digest, attempts, max_attempts, "
                    " resend_available_at, expires_at) "
                    "VALUES (%s, %s, 'register_verify', 1, %s, 0, 5, %s, %s)",
                    (
                        uuid4(),
                        doer_id,
                        secrets.token_bytes(32),
                        now + timedelta(seconds=60),
                        now + timedelta(minutes=10),
                    ),
                )

                # Devices & notifications
                admin.execute(
                    "INSERT INTO devices.device_bindings "
                    "(id, principal_id, session_id, installation_id, platform, "
                    " token_fingerprint, encrypted_token, binding_generation) "
                    "VALUES (%s, %s, %s, 'install-s66-doer-01', 'android', %s, %s, 1)",
                    (
                        uuid4(),
                        doer_id,
                        s_doer,
                        hashlib.sha256(b"fcm-doer-s66").digest(),
                        encrypt_token("fcm-doer-token-s66"),
                    ),
                )
                admin.execute(
                    "INSERT INTO notifications.notification_prefs "
                    "(id, principal_id, category, push_enabled, quiet_hours_enabled) "
                    "VALUES (%s, %s, 'chat', true, false)",
                    (uuid4(), doer_id),
                )
                admin.execute(
                    "INSERT INTO notifications.inbox_items "
                    "(id, principal_id, event_id, category, target_kind, target_id, "
                    " actor_id, summary, expires_at) "
                    "VALUES (%s, %s, %s, 'chat', 'circle', %s, %s, 'Canary inbox', %s)",
                    (uuid4(), doer_id, uuid4(), main_circle, helper_id, now + timedelta(days=30)),
                )
                admin.execute(
                    "INSERT INTO safety.user_blocks (id, blocker_id, blocked_id, active) "
                    "VALUES (%s, %s, %s, true)",
                    (uuid4(), doer_id, reviewer_id),
                )

                # Circles: main (leader owns; doer/helper/reviewer are members),
                # transfer (doer owns; helper is member), solo (doer owns alone).
                for cid, name, owner in (
                    (main_circle, "Main S66 Circle", leader_id),
                    (transfer_circle, "Transfer S66 Circle", doer_id),
                    (solo_circle, "Solo S66 Circle", doer_id),
                ):
                    admin.execute(
                        "INSERT INTO circles.circles "
                        "(id, name_display, name_normalized, capacity, leader_id, "
                        " invite_secret_hash) "
                        "VALUES (%s, %s, %s, 6, %s, 'secret-hash')",
                        (cid, name, name.lower(), owner),
                    )
                for cid, pid, role in (
                    (main_circle, leader_id, "leader"),
                    (main_circle, doer_id, "member"),
                    (main_circle, helper_id, "member"),
                    (main_circle, reviewer_id, "member"),
                    (transfer_circle, doer_id, "leader"),
                    (transfer_circle, helper_id, "member"),
                    (solo_circle, doer_id, "leader"),
                ):
                    admin.execute(
                        "INSERT INTO circles.membership_periods "
                        "(id, circle_id, principal_id, role, joined_at) "
                        "VALUES (%s, %s, %s, %s, %s)",
                        (uuid4(), cid, pid, role, now - timedelta(hours=2)),
                    )

                # Goals, revisions, instances, logs, streak state
                admin.execute("SELECT set_config('rise.scope', 'worker:goals', true)")
                admin.execute(
                    "INSERT INTO goals.goals "
                    "(id, owner_id, title, unit, created_local_date, created_at) "
                    "VALUES (%s, %s, %s, 'count', %s, %s)",
                    (goal_id, doer_id, CANARY_GOAL, today, now),
                )
                admin.execute(
                    "INSERT INTO goals.goal_revisions "
                    "(id, goal_id, owner_id, effective_date, daily_target) "
                    "VALUES (%s, %s, %s, %s, 5)",
                    (uuid4(), goal_id, doer_id, today),
                )
                admin.execute(
                    "INSERT INTO goals.goal_instances "
                    "(id, goal_id, owner_id, local_date, target_snapshot, unit_snapshot) "
                    "VALUES (%s, %s, %s, %s, 5, 'count')",
                    (inst_id, goal_id, doer_id, today),
                )
                admin.execute(
                    "INSERT INTO activity.activity_logs "
                    "(id, owner_id, goal_id, instance_id, client_uuid, local_date, amount) "
                    "VALUES (%s, %s, %s, %s, %s, %s, 5)",
                    (log_id, doer_id, goal_id, inst_id, uuid4(), today),
                )
                admin.execute(
                    "INSERT INTO goals.streak_state (goal_id, owner_id, current_streak) "
                    "VALUES (%s, %s, 3)",
                    (goal_id, doer_id),
                )

                # Chat messages & reactions
                admin.execute("SELECT set_config('rise.scope', 'worker:chat', true)")
                admin.execute(
                    "INSERT INTO chat.messages "
                    "(id, circle_id, sender_id, client_uuid, body, expires_at) "
                    "VALUES (%s, %s, %s, %s, %s, %s), (%s, %s, %s, %s, %s, %s)",
                    (
                        doer_msg_id,
                        main_circle,
                        doer_id,
                        uuid4(),
                        CANARY_CHAT,
                        now + timedelta(days=90),
                        helper_msg_id,
                        main_circle,
                        helper_id,
                        uuid4(),
                        "Helper message kept intact",
                        now + timedelta(days=90),
                    ),
                )
                admin.execute(
                    "INSERT INTO chat.reactions (id, message_id, actor_id, kind) "
                    "VALUES (%s, %s, %s, 'heart'), (%s, %s, %s, 'clap')",
                    (uuid4(), doer_msg_id, helper_id, uuid4(), helper_msg_id, doer_id),
                )

                # Consent contract, partner assignment, support action, usage, interventions
                admin.execute("SELECT set_config('rise.scope', 'worker:consent', true)")
                admin.execute(
                    "INSERT INTO consent.contracts "
                    "(id, circle_id, doer_id, helper_id, current_version, state, expires_at) "
                    "VALUES (%s, %s, %s, %s, 1, 'active', %s)",
                    (contract_id, main_circle, doer_id, helper_id, now + timedelta(days=30)),
                )
                admin.execute(
                    "INSERT INTO consent.contract_versions "
                    "(id, contract_id, version, conditions, expires_at, state) "
                    "VALUES (%s, %s, 1, '{}'::jsonb, %s, 'active')",
                    (uuid4(), contract_id, now + timedelta(days=30)),
                )
                admin.execute(
                    "INSERT INTO consent.contract_scopes (contract_id, version, scope, enabled) "
                    "VALUES (%s, 1, 'nudge', true)",
                    (contract_id,),
                )
                admin.execute(
                    "INSERT INTO consent.hidden_apps (owner_id, package_name) "
                    "VALUES (%s, 'com.example.privateapp')",
                    (doer_id,),
                )
                admin.execute("SELECT set_config('rise.scope', 'worker:partners', true)")
                admin.execute(
                    "INSERT INTO partners.helper_availability "
                    "(circle_id, helper_id, local_date, available) VALUES (%s, %s, %s, true)",
                    (main_circle, doer_id, today),
                )
                admin.execute(
                    "INSERT INTO partners.partner_assignments "
                    "(id, circle_id, doer_id, helper_id, local_date, contract_id, "
                    " contract_version, state, expires_at) "
                    "VALUES (%s, %s, %s, %s, %s, %s, 1, 'active', %s)",
                    (
                        uuid4(),
                        main_circle,
                        doer_id,
                        helper_id,
                        today,
                        contract_id,
                        now + timedelta(days=1),
                    ),
                )
                admin.execute("SELECT set_config('rise.scope', 'worker:support', true)")
                admin.execute(
                    "INSERT INTO support.support_actions "
                    "(id, effect_id, circle_id, contract_id, sender_id, target_id, kind, message, "
                    " local_date, contract_version, status) "
                    "VALUES (%s, %s, %s, %s, %s, %s, 'nudge', 'Keep going!', %s, 1, 'sent')",
                    (uuid4(), uuid4(), main_circle, contract_id, helper_id, doer_id, today),
                )
                admin.execute("SELECT set_config('rise.scope', 'worker:usage', true)")
                admin.execute(
                    "INSERT INTO usage.usage_sources "
                    "(id, owner_id, device_generation, purge_after) "
                    "VALUES (%s, %s, 'gen-1', %s)",
                    (usage_src_id, doer_id, now + timedelta(days=30)),
                )
                admin.execute(
                    "INSERT INTO usage.usage_days "
                    "(id, owner_id, source_id, device_generation, local_date, revision, "
                    " observed_seconds, coverage, as_of, purge_after) "
                    "VALUES (%s, %s, %s, 'gen-1', %s, 1, 1200, 'COMPLETE', %s, %s)",
                    (usage_day_id, doer_id, usage_src_id, today, now, now + timedelta(days=30)),
                )
                admin.execute(
                    "INSERT INTO usage.app_usage "
                    "(id, usage_day_id, owner_id, app_package, observed_seconds, purge_after) "
                    "VALUES (%s, %s, %s, 'com.example.focus', 600, %s)",
                    (uuid4(), usage_day_id, doer_id, now + timedelta(days=30)),
                )
                admin.execute("SELECT set_config('rise.scope', 'worker:interventions', true)")
                admin.execute(
                    "INSERT INTO interventions.intervention_rules "
                    "(id, doer_id, app_package, daily_budget_minutes) "
                    "VALUES (%s, %s, 'com.example.focus', 30)",
                    (uuid4(), doer_id),
                )
                admin.execute(
                    "INSERT INTO interventions.episodes "
                    "(id, doer_id, app_package, local_date, last_revision, highest_stage) "
                    "VALUES (%s, %s, 'com.example.focus', %s, 1, 1)",
                    (episode_id, doer_id, today),
                )

                # Challenge, passed win (scheduled credit race), dispute & unattached media intent
                admin.execute("SELECT set_config('rise.scope', 'worker:challenges', true)")
                admin.execute(
                    "INSERT INTO challenges.challenges "
                    "(id, circle_id, creator_id, conditions, deadline, mode) "
                    "VALUES (%s, %s, %s, 'Walk 5k', %s, 'manual_proof')",
                    (challenge_id, main_circle, reviewer_id, now + timedelta(days=1)),
                )
                admin.execute(
                    "INSERT INTO challenges.challenge_attempts "
                    "(id, challenge_id, circle_id, participant_id, reviewer_id, mode, state, "
                    " version, deadline, settled_at) "
                    "VALUES (%s, %s, %s, %s, %s, 'manual_proof', 'failed', 3, %s, %s), "
                    "       (%s, %s, %s, %s, %s, 'manual_proof', 'waiting_review', 2, %s, NULL)",
                    (
                        att_doer,
                        challenge_id,
                        main_circle,
                        doer_id,
                        reviewer_id,
                        now + timedelta(days=1),
                        now,
                        att_other,
                        challenge_id,
                        main_circle,
                        helper_id,
                        doer_id,
                        now + timedelta(days=1),
                    ),
                )
                # Second challenge for passed attempt used in scheduled credit race
                ch_win = uuid4()
                admin.execute(
                    "INSERT INTO challenges.challenges "
                    "(id, circle_id, creator_id, conditions, deadline, mode) "
                    "VALUES (%s, %s, %s, 'Read 20 pages', %s, 'manual_proof')",
                    (ch_win, main_circle, reviewer_id, now + timedelta(days=1)),
                )
                admin.execute(
                    "INSERT INTO challenges.challenge_attempts "
                    "(id, challenge_id, circle_id, participant_id, reviewer_id, mode, state, "
                    " version, deadline, settled_at) "
                    "VALUES (%s, %s, %s, %s, %s, 'manual_proof', 'passed', 3, %s, %s)",
                    (
                        att_win,
                        ch_win,
                        main_circle,
                        doer_id,
                        reviewer_id,
                        now + timedelta(days=1),
                        now,
                    ),
                )
                admin.execute(
                    "INSERT INTO challenges.attempt_results "
                    "(attempt_id, outcome, reason, source, revision, qualification_date, "
                    " resolved_at) "
                    "VALUES (%s, 'passed', 'verified', 'human_review', 1, %s, %s)",
                    (att_win, today, now),
                )

                admin.execute("SELECT set_config('rise.scope', 'worker:disputes', true)")
                admin.execute(
                    "INSERT INTO disputes.disputes "
                    "(id, attempt_id, opened_by, participant_id, reviewer_id, initial_outcome, "
                    " status, opened_at, statement_due_at, review_target_at) "
                    "VALUES (%s, %s, %s, %s, %s, 'failed', 'open', %s, %s, %s)",
                    (
                        dispute_id,
                        att_doer,
                        doer_id,
                        doer_id,
                        reviewer_id,
                        now,
                        now + timedelta(hours=12),
                        now + timedelta(hours=48),
                    ),
                )
                admin.execute(
                    "INSERT INTO disputes.statements (id, case_id, party_id, role, body) "
                    "VALUES (%s, %s, %s, 'appellant', %s)",
                    (uuid4(), dispute_id, doer_id, CANARY_DISPUTE),
                )

                # Unattached media intent owned by doer + view grant where doer is reviewer
                admin.execute("SELECT set_config('rise.scope', 'worker:media', true)")
                admin.execute(
                    "INSERT INTO media.media_intents "
                    "(id, owner_id, attempt_id, object_key, kind, mime_type, byte_length, "
                    " sha256_hex, state, expires_at) "
                    "VALUES (%s, %s, %s, %s, 'image', 'image/png', %s, %s, 'pending_upload', %s), "
                    "       (%s, %s, %s, %s, 'image', 'image/png', %s, %s, 'ready', %s)",
                    (
                        media_intent_id,
                        doer_id,
                        att_doer,
                        f"quarantine/{doer_id}/{att_doer}/{media_intent_id}",
                        len(raw_png),
                        png_hex,
                        now + timedelta(minutes=15),
                        media_intent_other,
                        helper_id,
                        att_other,
                        f"quarantine/{helper_id}/{att_other}/{media_intent_other}",
                        len(raw_png),
                        png_hex,
                        now + timedelta(minutes=15),
                    ),
                )
                admin.execute(
                    "INSERT INTO media.media_assets "
                    "(id, intent_id, owner_id, attempt_id, sanitized_key, mime_type, byte_length, "
                    " width, height, sha256_hex, expires_at, attached_at) "
                    "VALUES (%s, %s, %s, %s, %s, 'image/png', %s, 32, 32, %s, %s, %s)",
                    (
                        media_asset_other,
                        media_intent_other,
                        helper_id,
                        att_other,
                        f"sanitized/{helper_id}/{att_other}/{media_asset_other}",
                        len(raw_png),
                        png_hex,
                        now + timedelta(minutes=15),
                        now,
                    ),
                )
                doer_view_opaque = secrets.token_urlsafe(32)
                admin.execute(
                    "INSERT INTO media.view_grants "
                    "(id, jti, sid, asset_id, attempt_id, reviewer_id, opaque_token, expires_at) "
                    "VALUES (%s, %s, %s, %s, %s, %s, %s, %s)",
                    (
                        view_grant_id,
                        uuid4(),
                        s_doer,
                        media_asset_other,
                        att_other,
                        doer_id,
                        doer_view_opaque,
                        now + timedelta(minutes=1),
                    ),
                )

                # Competition team roster, week standings, XP & badge
                admin.execute("SELECT set_config('rise.scope', 'worker:competition', true)")
                admin.execute(
                    "INSERT INTO competition.competition_weeks "
                    "(id, circle_id, week_start, week_key, revision, provisional) "
                    "VALUES (%s, %s, %s, %s, 1, true)",
                    (week_id, main_circle, week_start, week_start.isoformat()),
                )
                admin.execute(
                    "INSERT INTO competition.standings "
                    "(id, week_id, principal_id, revision, score, rank, provisional) "
                    "VALUES (%s, %s, %s, 1, 10, 1, true)",
                    (uuid4(), week_id, doer_id),
                )
                admin.execute(
                    "INSERT INTO competition.teams (id, circle_id, format, name, created_by) "
                    "VALUES (%s, %s, 'pair', 'S66 Pair', %s)",
                    (team_id, main_circle, doer_id),
                )
                admin.execute(
                    "INSERT INTO competition.week_rosters "
                    "(id, team_id, circle_id, week_start, format, target_size, status) "
                    "VALUES (%s, %s, %s, %s, 'pair', 2, 'eligible')",
                    (roster_id, team_id, main_circle, week_start),
                )
                admin.execute(
                    "INSERT INTO competition.roster_members "
                    "(id, roster_id, circle_id, week_start, principal_id, state) "
                    "VALUES (%s, %s, %s, %s, %s, 'active'), (%s, %s, %s, %s, %s, 'active')",
                    (
                        uuid4(),
                        roster_id,
                        main_circle,
                        week_start,
                        doer_id,
                        uuid4(),
                        roster_id,
                        main_circle,
                        week_start,
                        helper_id,
                    ),
                )
                admin.execute(
                    "INSERT INTO competition.xp_balances "
                    "(principal_id, xp_total, verified_win_count) "
                    "VALUES (%s, 100, 10), (%s, 50, 5)",
                    (doer_id, helper_id),
                )
                admin.execute(
                    "INSERT INTO competition.badge_grants (id, principal_id, badge_code) "
                    "VALUES (%s, %s, 'tenth_verified_win')",
                    (uuid4(), doer_id),
                )

                # Ritual organized by doer with helper participating
                admin.execute("SELECT set_config('rise.scope', 'worker:rituals', true)")
                admin.execute(
                    "INSERT INTO rituals.rituals "
                    "(id, circle_id, organizer_id, title, organizer_zone, duration_minutes, "
                    " recurrence, occurrence_count, status) "
                    "VALUES (%s, %s, %s, %s, 'UTC', 30, 'once', 1, 'active')",
                    (ritual_id, main_circle, doer_id, CANARY_RITUAL),
                )
                admin.execute(
                    "INSERT INTO rituals.ritual_members "
                    "(id, ritual_id, circle_id, principal_id, role, status) "
                    "VALUES (%s, %s, %s, %s, 'organizer', 'accepted'), "
                    "       (%s, %s, %s, %s, 'participant', 'accepted')",
                    (
                        uuid4(),
                        ritual_id,
                        main_circle,
                        doer_id,
                        uuid4(),
                        ritual_id,
                        main_circle,
                        helper_id,
                    ),
                )
                admin.execute(
                    "INSERT INTO rituals.occurrences "
                    "(id, ritual_id, circle_id, seq, starts_at, ends_at, status) "
                    "VALUES (%s, %s, %s, 1, %s, %s, 'scheduled')",
                    (
                        occ_id,
                        ritual_id,
                        main_circle,
                        now + timedelta(hours=2),
                        now + timedelta(hours=3),
                    ),
                )
                admin.execute(
                    "INSERT INTO rituals.checkins "
                    "(id, occurrence_id, ritual_id, circle_id, principal_id) "
                    "VALUES (%s, %s, %s, %s, %s)",
                    (uuid4(), occ_id, ritual_id, main_circle, doer_id),
                )

                # Pending outbox event targeting helper_msg_id (doer is a member recipient)
                admin.execute(
                    "INSERT INTO infra.outbox_events "
                    "(event_id, stream, seq, kind, resource_id, version, occurred_at) "
                    "VALUES (%s, %s, 1, 'chat.message.created', %s, 1, %s)",
                    (pending_chat_event, main_circle, helper_msg_id, now),
                )

        app = create_app()
        keys = JwtKeySet.from_env()
        doer_tok, _ = keys.issue_access(doer_id, s_doer)
        helper_tok, _ = keys.issue_access(helper_id, s_helper)
        doer_hdr = {"Authorization": f"Bearer {doer_tok}"}
        helper_hdr = {"Authorization": f"Bearer {helper_tok}"}
        mailer = _CaptureMail()
        deliver_otp = make_deletion_otp_deliver(mail_factory=lambda: mailer)

        async with (
            app.router.lifespan_context(app),
            AsyncClient(transport=ASGITransport(app=app), base_url="http://localhost") as cli,
        ):
            # 1. Leader blocker: doer owns transfer_circle & solo_circle -> 409
            imp1 = await cli.get("/v1/me/deletion-impact", headers=doer_hdr)
            assert imp1.status_code == 200
            assert imp1.json()["can_delete"] is False
            assert len(imp1.json()["owned_circles"]) == 2
            blocked = await cli.post(
                "/v1/me/deletion", headers=doer_hdr, json={"password": pw_plain}
            )
            assert blocked.status_code == 409

            # Transfer transfer_circle to helper & disband solo_circle via real REST API
            offer = await cli.post(
                f"/v1/circles/{transfer_circle}/transfer",
                headers={**doer_hdr, "Idempotency-Key": str(uuid4())},
                json={"successor_id": str(helper_id)},
            )
            assert offer.status_code == 201, offer.text
            offer_id = offer.json()["id"]
            accept = await cli.post(
                f"/v1/transfers/{offer_id}/accept",
                headers={**helper_hdr, "Idempotency-Key": str(uuid4())},
            )
            assert accept.status_code == 200, accept.text
            disband = await cli.post(
                f"/v1/circles/{solo_circle}/disband",
                headers={**doer_hdr, "Idempotency-Key": str(uuid4())},
            )
            assert disband.status_code == 200, disband.text

            imp2 = await cli.get("/v1/me/deletion-impact", headers=doer_hdr)
            assert imp2.status_code == 200
            assert imp2.json()["can_delete"] is True

            # Login to capture a real refresh token for post-deletion replay checks
            login_ok = await cli.post(
                "/v1/auth/login",
                json={"email": CANARY_EMAIL, "password": pw_plain, "device_id": "s66-dev"},
            )
            assert login_ok.status_code == 200
            live_refresh = login_ok.json()["refresh_token"]
            live_access = login_ok.json()["access_token"]
            live_hdr = {"Authorization": f"Bearer {live_access}"}

            # 2. Race accepted deletion against login, active view, refresh, and sync
            del_resp, login_race, me_race, refresh_race, sync_race = await asyncio.gather(
                cli.post("/v1/me/deletion", headers=doer_hdr, json={"password": pw_plain}),
                cli.post(
                    "/v1/auth/login",
                    json={"email": CANARY_EMAIL, "password": pw_plain, "device_id": "race-dev"},
                ),
                cli.get("/v1/me", headers=live_hdr),
                cli.post("/v1/auth/refresh", json={"refresh_token": live_refresh}),
                cli.get(f"/v1/sync?stream=user:{doer_id}&cursor=0", headers=live_hdr),
            )
            race_statuses = {
                "deletion": del_resp.status_code,
                "login": login_race.status_code,
                "me": me_race.status_code,
                "refresh": refresh_race.status_code,
                "sync": sync_race.status_code,
            }
            assert del_resp.status_code == 202, del_resp.text
            req_id = UUID(del_resp.json()["request_id"])
            receipt_token = del_resp.json()["receipt_token"]
            assert receipt_token

            # 3. After accepted deletion: old JWT, refresh, login, sync, media view grant ALL fail
            assert (await cli.get("/v1/me", headers=doer_hdr)).status_code == 401
            assert (await cli.get("/v1/me", headers=live_hdr)).status_code == 401
            assert (
                await cli.post(
                    "/v1/auth/login",
                    json={"email": CANARY_EMAIL, "password": pw_plain, "device_id": "after-dev"},
                )
            ).status_code == 401
            assert (
                await cli.post("/v1/auth/refresh", json={"refresh_token": live_refresh})
            ).status_code == 401
            assert (
                await cli.get(f"/v1/sync?stream=user:{doer_id}&cursor=0", headers=live_hdr)
            ).status_code == 401
            assert (
                await cli.get(f"/v1/media/view/{doer_view_opaque}", headers=doer_hdr)
            ).status_code in {401, 403, 410}
            assert (
                await cli.get(f"/v1/circles/{main_circle}/members", headers=doer_hdr)
            ).status_code == 401

            # Receipt polling works with header & legacy path; duplicate/bad header -> 404
            rec_hdr = await cli.get(
                "/v1/erasure-status", headers={"X-Erasure-Receipt": receipt_token}
            )
            assert rec_hdr.status_code == 200
            assert rec_hdr.headers["cache-control"] == "no-store"
            assert rec_hdr.json()["status"] == "pending"
            assert (await cli.get("/v1/erasure-status")).status_code == 404
            assert (
                await cli.get("/v1/erasure-status", headers={"X-Erasure-Receipt": "bad-token-val"})
            ).status_code == 404
            # Ensure zero canary leaks in receipt JSON
            for canary in CANARY_TOKENS:
                assert canary not in rec_hdr.text

            # 4. Also exercise public web deletion path on web_doer_id & verify grant replay denied
            page = await cli.get("/delete-account")
            assert page.status_code == 200
            csrf = _extract_input(page.text, "csrf_token")
            web_req = await cli.post(
                "/delete-account/request",
                data={"email": "web-erase-s66@example.com", "csrf_token": csrf},
            )
            assert web_req.status_code == 202
            with _connect_admin(pg_port, secret) as conn:
                otp_row = conn.execute(
                    "SELECT event_id, stream, seq, kind, resource_id, version, occurred_at "
                    "FROM infra.outbox_events WHERE kind = 'identity.deletion_otp.requested'"
                ).fetchone()
            assert otp_row is not None
            await deliver_otp(
                Event(
                    event_id=UUID(str(otp_row[0])),
                    stream=UUID(str(otp_row[1])),
                    seq=int(otp_row[2]),
                    kind=str(otp_row[3]),
                    resource_id=UUID(str(otp_row[4])),
                    version=int(otp_row[5]),
                    occurred_at=otp_row[6],
                )
            )
            web_code = mailer.sent[0][1]
            web_ver = await cli.post(
                "/delete-account/verify",
                data={
                    "email": "web-erase-s66@example.com",
                    "code": web_code,
                    "csrf_token": csrf,
                },
            )
            assert web_ver.status_code == 200
            web_grant = _extract_input(web_ver.text, "deletion_grant")
            web_conf = await cli.post(
                "/delete-account/confirm",
                data={
                    "deletion_grant": web_grant,
                    "confirm_irreversible": "yes",
                    "csrf_token": csrf,
                },
            )
            assert web_conf.status_code == 202
            web_receipt = _extract_receipt(web_conf.text)
            assert (
                await cli.post(
                    "/delete-account/confirm",
                    data={
                        "deletion_grant": web_grant,
                        "confirm_irreversible": "yes",
                        "csrf_token": csrf,
                    },
                )
            ).status_code == 401
            assert (
                await cli.get("/v1/erasure-status", headers={"X-Erasure-Receipt": web_receipt})
            ).json()["status"] == "pending"

        # 5. Execute cascade (twice, idempotent) + race pending outbox delivery & scheduled credit
        worker_db = Database("worker")
        try:
            async with worker_db.transaction() as session:
                assert (
                    await execute_erasure_cascade(session, request_id=req_id, now=now)
                    == "completed"
                )
                assert (
                    await execute_erasure_cascade(session, request_id=req_id, now=now)
                    == "completed"
                )

            # Race outbox delivery after deletion cascade
            chat_evt = Event(
                event_id=pending_chat_event,
                stream=main_circle,
                seq=1,
                kind="chat.message.created",
                resource_id=helper_msg_id,
                version=1,
                occurred_at=now,
            )
            async with worker_db.transaction() as session:
                await session.execute(text("SELECT set_config('rise.scope', 'worker:notif', true)"))
                await dispatch_event_to_inbox(session, chat_evt)
                await push_delivery_effect(session, chat_evt)

            # Check scheduled credit race after erasure cascade
            async with worker_db.transaction() as session:
                credit_res = await reconcile_day(
                    session,
                    member_id=doer_id,
                    circle_id=main_circle,
                    local_date=today,
                    cause_id=uuid4(),
                )
        finally:
            await worker_db.engine.dispose()

        # 6. Verify tombstones, scrubbed tables, canary scans, and peer preservation
        # Query under postgres superuser so FORCE RLS cannot hide leftover rows or leaked PII.
        findings: list[str] = []
        if any(code >= 500 for code in race_statuses.values()):
            findings.append(f"race returned 5xx: {race_statuses}")
        with _connect_admin(pg_port, secret) as admin:
            with admin.transaction():
                assert admin.execute(
                    "SELECT state FROM identity.principals WHERE id = %s", (doer_id,)
                ).fetchone() == ("tombstone",)
                # Scrubbed tables for doer_id
                zero_checks = (
                    ("SELECT count(*) FROM identity.users WHERE principal_id = %s", doer_id),
                    (
                        "SELECT count(*) FROM identity.otp_challenges WHERE principal_id = %s",
                        doer_id,
                    ),
                    ("SELECT count(*) FROM identity.reset_grants WHERE principal_id = %s", doer_id),
                    (
                        "SELECT count(*) FROM identity.terms_acceptances WHERE principal_id = %s",
                        doer_id,
                    ),
                    (
                        "SELECT count(*) FROM devices.device_bindings WHERE principal_id = %s",
                        doer_id,
                    ),
                    ("SELECT count(*) FROM goals.goals WHERE owner_id = %s", doer_id),
                    ("SELECT count(*) FROM activity.activity_logs WHERE owner_id = %s", doer_id),
                    ("SELECT count(*) FROM chat.messages WHERE sender_id = %s", doer_id),
                    ("SELECT count(*) FROM chat.reactions WHERE actor_id = %s", doer_id),
                    (
                        "SELECT count(*) FROM notifications.notification_prefs "
                        "WHERE principal_id = %s",
                        doer_id,
                    ),
                    (
                        "SELECT count(*) FROM support.support_actions "
                        "WHERE sender_id = %s OR target_id = %s",
                        (doer_id, doer_id),
                    ),
                    ("SELECT count(*) FROM consent.hidden_apps WHERE owner_id = %s", doer_id),
                    (
                        "SELECT count(*) FROM consent.contracts "
                        "WHERE doer_id = %s OR helper_id = %s",
                        (doer_id, doer_id),
                    ),
                    (
                        "SELECT count(*) FROM partners.partner_assignments "
                        "WHERE doer_id = %s OR helper_id = %s",
                        (doer_id, doer_id),
                    ),
                    (
                        "SELECT count(*) FROM partners.helper_availability WHERE helper_id = %s",
                        doer_id,
                    ),
                    ("SELECT count(*) FROM interventions.episodes WHERE doer_id = %s", doer_id),
                    (
                        "SELECT count(*) FROM interventions.intervention_rules WHERE doer_id = %s",
                        doer_id,
                    ),
                    ("SELECT count(*) FROM usage.usage_sources WHERE owner_id = %s", doer_id),
                    (
                        "SELECT count(*) FROM safety.user_blocks "
                        "WHERE blocker_id = %s OR blocked_id = %s",
                        (doer_id, doer_id),
                    ),
                    ("SELECT count(*) FROM profile.zone_periods WHERE principal_id = %s", doer_id),
                    ("SELECT count(*) FROM competition.standings WHERE principal_id = %s", doer_id),
                    ("SELECT count(*) FROM rituals.checkins WHERE principal_id = %s", doer_id),
                    ("SELECT count(*) FROM media.view_grants WHERE reviewer_id = %s", doer_id),
                    ("SELECT count(*) FROM media.media_intents WHERE owner_id = %s", doer_id),
                    ("SELECT count(*) FROM disputes.statements WHERE party_id = %s", doer_id),
                )
                for q, params in zero_checks:
                    tup = params if isinstance(params, tuple) else (params,)
                    cnt = admin.execute(q, tup).fetchone()
                    assert cnt == (0,), f"leftover data for {q}: {cnt}"

                # Transition checks (withdrawn / canceled)
                assert admin.execute(
                    "SELECT state FROM competition.roster_members "
                    "WHERE roster_id = %s AND principal_id = %s",
                    (roster_id, doer_id),
                ).fetchone() == ("withdrawn",)
                assert admin.execute(
                    "SELECT status FROM rituals.rituals WHERE id = %s", (ritual_id,)
                ).fetchone() == ("canceled",)
                assert admin.execute(
                    "SELECT status FROM rituals.ritual_members "
                    "WHERE ritual_id = %s AND principal_id = %s",
                    (ritual_id, doer_id),
                ).fetchone() == ("withdrawn",)

                # Helper peer data preserved
                assert admin.execute(
                    "SELECT xp_total FROM competition.xp_balances WHERE principal_id = %s",
                    (helper_id,),
                ).fetchone() == (50,)
                assert admin.execute(
                    "SELECT count(*) FROM chat.messages WHERE id = %s", (helper_msg_id,)
                ).fetchone() == (1,)

                # Assert no canary PII in erasure tables, audit_events, outbox_events, or jobs
                for schema, name in (
                    ("erasure", "erasure_requests"),
                    ("erasure", "erasure_tasks"),
                    ("erasure", "erasure_journal"),
                    ("erasure", "web_deletion_grants"),
                    ("infra", "audit_events"),
                    ("infra", "outbox_events"),
                    ("infra", "jobs"),
                ):
                    tbl = f"{schema}.{name}"
                    query = sql.SQL("SELECT row_to_json(t)::text FROM {} t").format(
                        sql.Identifier(schema, name)
                    )
                    rows = admin.execute(query).fetchall()
                    blob = "\n".join(r[0] for r in rows)
                    assert receipt_token not in blob, f"raw receipt token leaked in {tbl}"
                    for canary in CANARY_TOKENS:
                        assert canary not in blob, f"canary '{canary}' leaked in {tbl}"

                # Record real findings from races & leftovers (do not mask product bugs!)
                leaked_inbox = admin.execute(
                    "SELECT count(*) FROM notifications.inbox_items WHERE principal_id = %s",
                    (doer_id,),
                ).fetchone()
                if leaked_inbox != (0,):
                    findings.append(
                        f"outbox delivery created inbox item for tombstoned user: {leaked_inbox}"
                    )
                leaked_xp = admin.execute(
                    "SELECT count(*) FROM competition.xp_balances WHERE principal_id = %s",
                    (doer_id,),
                ).fetchone()
                leaked_mday = admin.execute(
                    "SELECT count(*) FROM competition.member_days WHERE principal_id = %s",
                    (doer_id,),
                ).fetchone()
                if leaked_xp != (0,) or leaked_mday != (0,):
                    findings.append(
                        "scheduled credit recreated XP/member_days for tombstoned user "
                        f"(credit_res={credit_res}, xp={leaked_xp}, member_days={leaked_mday})"
                    )
                open_membership = admin.execute(
                    "SELECT count(*) FROM circles.membership_periods "
                    "WHERE principal_id = %s AND ended_at IS NULL",
                    (doer_id,),
                ).fetchone()
                if open_membership != (0,):
                    findings.append(
                        "tombstoned user still has open circle membership_periods: "
                        f"{open_membership}"
                    )
                leaked_usage_days = admin.execute(
                    "SELECT count(*) FROM usage.usage_days WHERE owner_id = %s",
                    (doer_id,),
                ).fetchone()
                if leaked_usage_days != (0,):
                    findings.append(f"leftover usage.usage_days: {leaked_usage_days}")
                leaked_app_usage = admin.execute(
                    "SELECT count(*) FROM usage.app_usage WHERE owner_id = %s",
                    (doer_id,),
                ).fetchone()
                if leaked_app_usage != (0,):
                    findings.append(f"leftover usage.app_usage: {leaked_app_usage}")
                leaked_team = admin.execute(
                    "SELECT count(*) FROM competition.teams WHERE created_by = %s",
                    (doer_id,),
                ).fetchone()
                if leaked_team != (0,):
                    findings.append(f"leftover competition.teams: {leaked_team}")

        # 7. Completed receipt & email re-registration with brand-new principal ID
        async with (
            app.router.lifespan_context(app),
            AsyncClient(transport=ASGITransport(app=app), base_url="http://localhost") as cli,
        ):
            rec_done = await cli.get(
                "/v1/erasure-status", headers={"X-Erasure-Receipt": receipt_token}
            )
            assert rec_done.status_code == 200
            assert rec_done.json()["status"] == "completed"
            for canary in CANARY_TOKENS:
                assert canary not in rec_done.text

            legacy_done = await cli.get(f"/v1/erasure/receipts/{receipt_token}")
            assert legacy_done.status_code == 200
            assert legacy_done.json()["status"] == "completed"

            rereg = await cli.post(
                "/v1/auth/register",
                headers={"Idempotency-Key": str(uuid4())},
                json={
                    "email": CANARY_EMAIL,
                    "password": pw_plain,
                    "display_name": "Brand New Account",
                    "zone": "UTC",
                    "adult_confirmed": True,
                    "terms_version": "v1.0",
                },
            )
            assert rereg.status_code == 202, rereg.text

            with _connect_admin(pg_port, secret) as admin:
                with admin.transaction():
                    new_row = admin.execute(
                        "SELECT u.principal_id, p.state "
                        "FROM identity.users u "
                        "JOIN identity.principals p ON p.id = u.principal_id "
                        "WHERE u.email_normalized = %s",
                        (CANARY_EMAIL,),
                    ).fetchone()
            assert new_row is not None
            new_pid = UUID(str(new_row[0]))
            assert new_pid != doer_id
            assert new_row[1] == "pending"

            # Old revoked JWT / receipt still cannot access new account
            assert (await cli.get("/v1/me", headers=doer_hdr)).status_code == 401

        assert not findings, "S66 privacy/erasure product gaps: " + "; ".join(findings)
