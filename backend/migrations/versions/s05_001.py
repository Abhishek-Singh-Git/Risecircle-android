"""Scoped mutation identity and audit receipts."""

import os

import sqlalchemy as sa
from alembic import op

from app.core.db.runtime import metadata
from app.core.security.schema_v1 import tables

revision = "s05_001"
down_revision = "s04_001"

MATCH = """actor_id::text = current_setting('rise.actor',true)
 AND operation = current_setting('rise.operation',true)
 AND scope::text = current_setting('rise.scope',true)"""


def upgrade() -> None:
    events, keys = tables(sa.MetaData(naming_convention=metadata.naming_convention))
    events.create(op.get_bind())
    keys.create(op.get_bind())
    op.execute("GRANT USAGE ON SCHEMA infra TO rise_purge")
    op.execute("ALTER TABLE infra.audit_events ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE infra.audit_events FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE infra.mutation_keys ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE infra.mutation_keys FORCE ROW LEVEL SECURITY")
    op.execute(
        "CREATE POLICY events_scope ON infra.audit_events TO api, worker USING ("
        + MATCH
        + ") WITH CHECK ("
        + MATCH
        + ")"
    )
    op.execute(
        "CREATE POLICY keys_scope ON infra.mutation_keys TO api, worker USING ("
        + MATCH
        + ") WITH CHECK ("
        + MATCH
        + ")"
    )
    op.execute("""CREATE POLICY reader ON infra.audit_events FOR SELECT TO restricted_admin
        USING (nullif(current_setting('rise.actor',true),'') IS NOT NULL
        AND current_setting('rise.operation',true)='audit.read'
        AND scope::text=current_setting('rise.scope',true))""")
    op.execute("""CREATE POLICY expired ON infra.mutation_keys TO rise_purge
                  USING (expires_at <= now()) WITH CHECK (false)""")
    op.execute("""CREATE POLICY retention ON infra.audit_events TO rise_purge
        USING (created_at < nullif(current_setting('rise.purge_before',true),'')::timestamptz
               AND created_at < now() - interval '72 hours') WITH CHECK (false)""")
    op.execute("GRANT SELECT ON infra.audit_events,infra.mutation_keys TO api, worker")
    op.execute(
        "GRANT INSERT (id,actor_id,operation,scope,outcome,resource_id) "
        "ON infra.audit_events TO api, worker"
    )
    op.execute(
        "GRANT INSERT (key,actor_id,operation,scope,digest,resource_id,event_id) "
        "ON infra.mutation_keys TO api, worker"
    )
    op.execute("GRANT SELECT ON infra.audit_events TO restricted_admin")
    op.execute("GRANT DELETE ON infra.audit_events,infra.mutation_keys TO rise_purge")


def downgrade() -> None:
    if os.getenv("APP_ENV") != "test":
        raise RuntimeError("disposable test database only")
    op.drop_table("mutation_keys", schema="infra")
    op.drop_table("audit_events", schema="infra")
    op.execute("REVOKE USAGE ON SCHEMA infra FROM rise_purge")
