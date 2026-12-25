"""Local and disposable migrations only. All DDL shares the transaction lock."""

import os
import re

from alembic import context
from sqlalchemy import URL, create_engine, text
from sqlalchemy.pool import NullPool

from app.admin.schema_v1 import tables as admin_tables
from app.domains.activity.schema_v1 import tables as activity_tables
from app.domains.challenges.schema_v1 import tables as challenges_tables
from app.domains.chat.schema_v1 import tables as chat_tables
from app.core.db.runtime import database_url, metadata
from app.core.limits.schema_v1 import buckets
from app.core.outbox.schema_v1 import tables as queue_tables
from app.core.security.schema_v1 import tables
from app.domains.circles.membership.schema_v1 import tables as ownership_tables
from app.domains.circles.schema_v1 import tables as circle_tables
from app.domains.competition.schema_v1 import tables as competition_tables
from app.domains.consent.schema_v1 import tables as consent_tables
from app.domains.devices.schema_v1 import tables as device_tables
from app.domains.disputes.schema_v1 import tables as disputes_tables
from app.domains.goals.schema_v1 import tables as goal_tables
from app.domains.goals.streaks.schema_v1 import tables as streak_tables
from app.domains.identity.recovery.schema_v1 import tables as recovery_tables
from app.domains.identity.schema_v1 import tables as identity_tables
from app.domains.interventions.schema_v1 import tables as interventions_tables
from app.domains.notifications.schema_v1 import tables as notif_tables
from app.domains.media.schema_v1 import tables as media_tables
from app.domains.partners.schema_v1 import tables as partner_tables
from app.domains.profile.schema_v1 import tables as profile_tables
from app.domains.rituals.schema_v1 import tables as rituals_tables
from app.core.lifecycle.schema_v1 import tables as lifecycle_tables
from app.domains.erasure.schema_v1 import tables as erasure_tables
from app.domains.safety.schema_v1 import tables as safety_tables
from app.domains.sessions.schema_v1 import tables as session_tables
from app.domains.support.schema_v1 import tables as support_tables
from app.domains.sync.schema_v1 import tables as sync_tables
from app.domains.timeouts.queue.schema_v1 import tables as timeout_queue_tables
from app.domains.timeouts.schema_v1 import tables as timeouts_tables
from app.domains.usage.schema_v1 import tables as usage_tables

if "infra.audit_events" not in metadata.tables:
    tables(metadata)
if "infra.jobs" not in metadata.tables:
    queue_tables(metadata)
if "infra.safety_limit_buckets" not in metadata.tables:
    buckets(metadata)
if "identity.principals" not in metadata.tables:
    identity_tables(metadata)
if "identity.reset_grants" not in metadata.tables:
    recovery_tables(metadata)
if "sessions.sessions" not in metadata.tables:
    session_tables(metadata)
if "profile.zone_periods" not in metadata.tables:
    profile_tables(metadata)
if "admin.admin_principals" not in metadata.tables:
    admin_tables(metadata)
if "safety.user_blocks" not in metadata.tables:
    safety_tables(metadata)
if "circles.circles" not in metadata.tables:
    circle_tables(metadata)
if "circles.ownership_offers" not in metadata.tables:
    ownership_tables(metadata)
if "notifications.inbox_items" not in metadata.tables:
    notif_tables(metadata)
if "devices.device_bindings" not in metadata.tables:
    device_tables(metadata)
if "sync.stream_heads" not in metadata.tables:
    sync_tables(metadata)
if "chat.messages" not in metadata.tables:
    chat_tables(metadata)
if "goals.goals" not in metadata.tables:
    goal_tables(metadata)
if "goals.goal_days" not in metadata.tables:
    streak_tables(metadata)
if "consent.contracts" not in metadata.tables:
    consent_tables(metadata)
if "partners.helper_availability" not in metadata.tables:
    partner_tables(metadata)
if "activity.activity_logs" not in metadata.tables:
    activity_tables(metadata)
if "usage.usage_sources" not in metadata.tables:
    usage_tables(metadata)
if "support.support_actions" not in metadata.tables:
    support_tables(metadata)
if "interventions.intervention_rules" not in metadata.tables:
    interventions_tables(metadata)
if "timeouts.timeout_leases" not in metadata.tables:
    timeouts_tables(metadata)
if "timeouts.timeout_queue" not in metadata.tables:
    timeout_queue_tables(metadata)
if "challenges.challenges" not in metadata.tables:
    challenges_tables(metadata)
if "media.media_intents" not in metadata.tables:
    media_tables(metadata)
if "disputes.disputes" not in metadata.tables:
    disputes_tables(metadata)
if "competition.member_days" not in metadata.tables:
    competition_tables(metadata)
if "rituals.rituals" not in metadata.tables:
    rituals_tables(metadata)
if "infra.retention_runs" not in metadata.tables:
    lifecycle_tables(metadata)
if "erasure.erasure_requests" not in metadata.tables:
    erasure_tables(metadata)
def _migration_url() -> URL:
    if os.getenv("MIGRATOR_ALLOW_REMOTE", "").strip().lower() != "true":
        return database_url("migrator")
    # Explicit opt-in for one-shot Alembic CLI runs against managed staging/prod PG17.
    # Runtime code (api/worker/scheduler) still strictly forbids migrator in runtime.py.
    host = (os.getenv("DB_HOST") or "").strip()
    port = (os.getenv("DB_PORT") or "5432").strip()
    db_name = (os.getenv("DB_NAME") or "").strip()
    sslmode = (os.getenv("DB_SSLMODE") or "verify-full").strip().lower()
    secret = os.getenv("DB_MIGRATOR_PASSWORD") or ""
    if (
        not secret
        or not re.fullmatch(r"[a-z0-9-]+(?:\.[a-z0-9-]+)+", host)
        or host == "127.0.0.1"
        or not re.fullmatch(r"[0-9]{1,5}", port)
        or not 1 <= int(port) <= 65535
        or not re.fullmatch(r"[a-z][a-z0-9_]{0,62}", db_name)
        or sslmode not in {"verify-full", "require"}
    ):
        raise RuntimeError("Invalid remote migrator database settings")
    return URL.create(
        "postgresql+psycopg",
        username="migrator",
        password=secret,
        host=host,
        port=int(port),
        database=db_name,
        query={"sslmode": sslmode, "connect_timeout": "5"},
    )


engine = create_engine(_migration_url(), poolclass=NullPool, hide_parameters=True)
with engine.begin() as conn:
    if conn.dialect.server_version_info is None or conn.dialect.server_version_info[0] != 17:
        raise RuntimeError("PostgreSQL 17 required")
    if not conn.scalar(text("SELECT pg_try_advisory_xact_lock(740004)")):
        raise RuntimeError("migration busy")
    conn.execute(text("SET LOCAL ROLE rise_owner"))
    conn.execute(text("SET LOCAL lock_timeout='3s'"))
    conn.execute(text("SET LOCAL statement_timeout='30s'"))
    context.configure(
        connection=conn,
        target_metadata=metadata,
        include_schemas=True,
        compare_type=True,
        compare_server_default=True,
    )
    with context.begin_transaction():
        context.run_migrations()
