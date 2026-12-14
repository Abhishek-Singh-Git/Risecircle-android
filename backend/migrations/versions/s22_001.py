"""Notifications schema: notification_prefs, inbox_items, FORCE RLS, and routines."""

import os

import sqlalchemy as sa
from alembic import op

from app.domains.notifications.schema_v1 import tables as notif_tables

revision = "s22_001"
down_revision = "s19_001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("CREATE SCHEMA notifications")
    op.execute("REVOKE ALL ON SCHEMA notifications FROM PUBLIC")
    op.execute("GRANT USAGE ON SCHEMA notifications TO api, worker")

    meta = sa.MetaData()
    created = notif_tables(meta)
    meta.create_all(op.get_bind())

    for table in created:
        op.execute(f"ALTER TABLE notifications.{table.name} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE notifications.{table.name} FORCE ROW LEVEL SECURITY")
        op.execute(
            f"REVOKE ALL ON notifications.{table.name} FROM PUBLIC, api, worker, restricted_admin"
        )
        op.execute(
            f"CREATE POLICY {table.name}_owner ON notifications.{table.name} "
            "FOR ALL TO rise_owner USING (true) WITH CHECK (true)"
        )

    op.execute("""CREATE FUNCTION notifications.upsert_inbox_item(
      p_id uuid,
      p_user uuid,
      p_event uuid,
      p_cat text,
      p_tkind text,
      p_tid uuid,
      p_actor uuid,
      p_summary text,
      p_expires timestamptz
    )
    RETURNS boolean
    LANGUAGE plpgsql
    SECURITY DEFINER
    SET search_path = pg_catalog, notifications, identity
    AS $$
    BEGIN
      IF NOT EXISTS (
        SELECT 1 FROM identity.principals p WHERE p.id = p_user AND p.state = 'active'
      ) THEN
        RETURN false;
      END IF;
      INSERT INTO notifications.inbox_items(
        id, principal_id, event_id, category, target_kind, target_id,
        actor_id, summary, created_at, expires_at, read_at
      ) VALUES (
        p_id, p_user, p_event, p_cat, p_tkind, p_tid,
        p_actor, p_summary, clock_timestamp(), p_expires, NULL
      )
      ON CONFLICT (principal_id, event_id, category) DO NOTHING;
      RETURN FOUND;
    END;
    $$""")

    op.execute("""CREATE FUNCTION notifications.list_inbox(p_user uuid, p_limit integer)
    RETURNS TABLE(
      id uuid,
      category text,
      target_kind text,
      target_id uuid,
      summary text,
      created_at timestamptz,
      expires_at timestamptz,
      read_at timestamptz
    )
    LANGUAGE sql
    SECURITY DEFINER
    SET search_path = pg_catalog, notifications, safety
    AS $$
      SELECT ii.id, ii.category, ii.target_kind, ii.target_id, ii.summary,
             ii.created_at, ii.expires_at, ii.read_at
        FROM notifications.inbox_items ii
       WHERE ii.principal_id = p_user
         AND ii.expires_at > clock_timestamp()
         AND (ii.actor_id IS NULL OR NOT safety.is_blocked(p_user, ii.actor_id))
       ORDER BY ii.created_at DESC, ii.id ASC
       LIMIT LEAST(GREATEST(p_limit, 1), 50);
    $$""")

    op.execute("""CREATE FUNCTION notifications.mark_inbox_read(p_id uuid, p_user uuid)
    RETURNS boolean
    LANGUAGE plpgsql
    SECURITY DEFINER
    SET search_path = pg_catalog, notifications
    AS $$
    BEGIN
      UPDATE notifications.inbox_items ii
         SET read_at = COALESCE(ii.read_at, clock_timestamp())
       WHERE ii.id = p_id
         AND ii.principal_id = p_user
         AND ii.expires_at > clock_timestamp();
      RETURN FOUND;
    END;
    $$""")

    op.execute("""CREATE FUNCTION notifications.get_prefs(p_user uuid)
    RETURNS TABLE(
      category text,
      push_enabled boolean,
      quiet_hours_enabled boolean
    )
    LANGUAGE sql
    SECURITY DEFINER
    SET search_path = pg_catalog, notifications
    AS $$
      SELECT np.category, np.push_enabled, np.quiet_hours_enabled
        FROM notifications.notification_prefs np
       WHERE np.principal_id = p_user;
    $$""")

    op.execute("""CREATE FUNCTION notifications.upsert_pref(
      p_user uuid,
      p_cat text,
      p_push boolean,
      p_quiet boolean
    )
    RETURNS void
    LANGUAGE plpgsql
    SECURITY DEFINER
    SET search_path = pg_catalog, notifications
    AS $$
    BEGIN
      INSERT INTO notifications.notification_prefs(
        id, principal_id, category, push_enabled, quiet_hours_enabled, updated_at
      ) VALUES (
        gen_random_uuid(), p_user, p_cat, p_push, p_quiet, clock_timestamp()
      )
      ON CONFLICT (principal_id, category) DO UPDATE
         SET push_enabled = EXCLUDED.push_enabled,
             quiet_hours_enabled = EXCLUDED.quiet_hours_enabled,
             updated_at = clock_timestamp();
    END;
    $$""")

    op.execute(
        "REVOKE ALL ON FUNCTION notifications.upsert_inbox_item("
        "uuid,uuid,uuid,text,text,uuid,uuid,text,timestamptz) FROM PUBLIC"
    )
    op.execute(
        "GRANT EXECUTE ON FUNCTION notifications.upsert_inbox_item("
        "uuid,uuid,uuid,text,text,uuid,uuid,text,timestamptz) TO worker"
    )
    for fn in (
        "list_inbox(uuid,integer)",
        "mark_inbox_read(uuid,uuid)",
        "get_prefs(uuid)",
        "upsert_pref(uuid,text,boolean,boolean)",
    ):
        op.execute(f"REVOKE ALL ON FUNCTION notifications.{fn} FROM PUBLIC")
        op.execute(f"GRANT EXECUTE ON FUNCTION notifications.{fn} TO api")


def downgrade() -> None:
    if os.getenv("APP_ENV") != "test":
        raise RuntimeError("disposable test database only")
    for fn in (
        "upsert_pref(uuid,text,boolean,boolean)",
        "get_prefs(uuid)",
        "mark_inbox_read(uuid,uuid)",
        "list_inbox(uuid,integer)",
        "upsert_inbox_item(uuid,uuid,uuid,text,text,uuid,uuid,text,timestamptz)",
    ):
        op.execute(f"DROP FUNCTION notifications.{fn}")
    for name in ("inbox_items", "notification_prefs"):
        op.drop_table(name, schema="notifications")
    op.execute("DROP SCHEMA notifications")
