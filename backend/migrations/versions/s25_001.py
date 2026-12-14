"""Chat schema: messages, reactions, FORCE RLS, and epoch-aware routines."""

import os

import sqlalchemy as sa
from alembic import op

from app.domains.chat.schema_v1 import tables as chat_tables
from app.domains.circles.schema_v1 import tables as circle_tables
from app.domains.identity.schema_v1 import tables as identity_tables

revision = "s25_001"
down_revision = "s24_001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("CREATE SCHEMA chat")
    op.execute("REVOKE ALL ON SCHEMA chat FROM PUBLIC")
    op.execute("GRANT USAGE ON SCHEMA chat TO api, worker")

    meta = sa.MetaData()
    identity_tables(meta)
    circle_tables(meta)
    created = chat_tables(meta)
    for table in created:
        table.create(op.get_bind())

    for table in created:
        op.execute(f"ALTER TABLE chat.{table.name} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE chat.{table.name} FORCE ROW LEVEL SECURITY")
        op.execute(f"REVOKE ALL ON chat.{table.name} FROM PUBLIC, api, worker, restricted_admin")
        op.execute(
            f"CREATE POLICY {table.name}_owner ON chat.{table.name} "
            "FOR ALL TO rise_owner USING (true) WITH CHECK (true)"
        )

    op.execute("""CREATE FUNCTION chat.list_messages(
      p_user uuid,
      p_circle uuid,
      p_limit integer
    )
    RETURNS TABLE(
      id uuid,
      circle_id uuid,
      sender_id uuid,
      sender_display_name text,
      body text,
      version bigint,
      heart_count bigint,
      clap_count bigint,
      thumbs_up_count bigint,
      my_reaction text,
      created_at timestamptz
    )
    LANGUAGE sql
    SECURITY DEFINER
    SET search_path = pg_catalog, chat, circles, identity, safety
    AS $$
      SELECT m.id,
             m.circle_id,
             m.sender_id,
             COALESCE(u.display_name, 'Member') AS sender_display_name,
             m.body,
             m.version,
             COALESCE((SELECT COUNT(*) FROM chat.reactions r WHERE r.message_id = m.id AND r.kind = 'heart'), 0),
             COALESCE((SELECT COUNT(*) FROM chat.reactions r WHERE r.message_id = m.id AND r.kind = 'clap'), 0),
             COALESCE((SELECT COUNT(*) FROM chat.reactions r WHERE r.message_id = m.id AND r.kind = 'thumbs_up'), 0),
             (SELECT r.kind FROM chat.reactions r WHERE r.message_id = m.id AND r.actor_id = p_user),
             m.created_at
        FROM chat.messages m
        JOIN circles.membership_periods mp
          ON mp.circle_id = m.circle_id
         AND mp.principal_id = p_user
         AND mp.ended_at IS NULL
        LEFT JOIN identity.users u ON u.principal_id = m.sender_id
       WHERE m.circle_id = p_circle
         AND m.deleted_at IS NULL
         AND m.expires_at > clock_timestamp()
         AND m.created_at >= mp.joined_at
         AND NOT safety.is_blocked(p_user, m.sender_id)
       ORDER BY m.created_at DESC, m.id ASC
       LIMIT LEAST(GREATEST(p_limit, 1), 50);
    $$""")

    op.execute("""CREATE FUNCTION chat.create_message(
      p_id uuid,
      p_circle uuid,
      p_sender uuid,
      p_client_uuid uuid,
      p_body text,
      p_expires timestamptz
    )
    RETURNS TABLE(
      status text,
      id uuid,
      sender_display_name text,
      body text,
      version bigint,
      heart_count bigint,
      clap_count bigint,
      thumbs_up_count bigint,
      my_reaction text,
      created_at timestamptz
    )
    LANGUAGE plpgsql
    SECURITY DEFINER
    SET search_path = pg_catalog, chat, circles, identity
    AS $$
    DECLARE
      v_existing chat.messages%ROWTYPE;
      v_disp text;
      v_now timestamptz := clock_timestamp();
    BEGIN
      IF NOT EXISTS (
        SELECT 1
          FROM circles.membership_periods mp
          JOIN circles.circles c ON c.id = mp.circle_id
         WHERE mp.circle_id = p_circle
           AND mp.principal_id = p_sender
           AND mp.ended_at IS NULL
           AND c.state = 'active'
      ) THEN
        RETURN QUERY SELECT 'forbidden'::text, NULL::uuid, NULL::text, NULL::text,
                            0::bigint, 0::bigint, 0::bigint, 0::bigint, NULL::text, v_now;
        RETURN;
      END IF;

      SELECT COALESCE(u.display_name, 'Member')
        INTO v_disp
        FROM identity.users u
       WHERE u.principal_id = p_sender;
      v_disp := COALESCE(v_disp, 'Member');

      SELECT *
        INTO v_existing
        FROM chat.messages m
       WHERE m.sender_id = p_sender
         AND m.client_uuid = p_client_uuid;

      IF FOUND THEN
        IF v_existing.circle_id <> p_circle OR v_existing.deleted_at IS NOT NULL THEN
          RETURN QUERY SELECT 'conflict'::text, NULL::uuid, NULL::text, NULL::text,
                              0::bigint, 0::bigint, 0::bigint, 0::bigint, NULL::text, v_now;
          RETURN;
        END IF;
        RETURN QUERY
        SELECT 'existing'::text,
               v_existing.id,
               v_disp,
               v_existing.body,
               v_existing.version,
               COALESCE((SELECT COUNT(*) FROM chat.reactions r WHERE r.message_id = v_existing.id AND r.kind = 'heart'), 0),
               COALESCE((SELECT COUNT(*) FROM chat.reactions r WHERE r.message_id = v_existing.id AND r.kind = 'clap'), 0),
               COALESCE((SELECT COUNT(*) FROM chat.reactions r WHERE r.message_id = v_existing.id AND r.kind = 'thumbs_up'), 0),
               (SELECT r.kind FROM chat.reactions r WHERE r.message_id = v_existing.id AND r.actor_id = p_sender),
               v_existing.created_at;
        RETURN;
      END IF;

      INSERT INTO chat.messages(
        id, circle_id, sender_id, client_uuid, body, version, created_at, deleted_at, expires_at
      ) VALUES (
        p_id, p_circle, p_sender, p_client_uuid, p_body, 1, v_now, NULL, p_expires
      );

      RETURN QUERY SELECT 'created'::text, p_id, v_disp, p_body, 1::bigint,
                          0::bigint, 0::bigint, 0::bigint, NULL::text, v_now;
    END;
    $$""")

    op.execute("""CREATE FUNCTION chat.delete_message(p_id uuid, p_actor uuid)
    RETURNS TABLE(outcome text, circle_id uuid, version bigint)
    LANGUAGE plpgsql
    SECURITY DEFINER
    SET search_path = pg_catalog, chat, circles
    AS $$
    DECLARE
      v_msg chat.messages%ROWTYPE;
    BEGIN
      SELECT *
        INTO v_msg
        FROM chat.messages m
       WHERE m.id = p_id
         FOR UPDATE;

      IF NOT FOUND THEN
        RETURN QUERY SELECT 'not_found'::text, NULL::uuid, 0::bigint;
        RETURN;
      END IF;

      IF v_msg.sender_id <> p_actor THEN
        RETURN QUERY SELECT 'forbidden'::text, v_msg.circle_id, v_msg.version;
        RETURN;
      END IF;

      IF v_msg.deleted_at IS NOT NULL THEN
        RETURN QUERY SELECT 'already_deleted'::text, v_msg.circle_id, v_msg.version;
        RETURN;
      END IF;

      DELETE FROM chat.reactions r WHERE r.message_id = p_id;
      UPDATE chat.messages m
         SET body = NULL,
             deleted_at = clock_timestamp(),
             version = m.version + 1
       WHERE m.id = p_id;

      RETURN QUERY SELECT 'deleted'::text, v_msg.circle_id, v_msg.version + 1;
    END;
    $$""")

    op.execute("""CREATE FUNCTION chat.set_reaction(
      p_msg uuid,
      p_actor uuid,
      p_kind text
    )
    RETURNS TABLE(
      outcome text,
      circle_id uuid,
      version bigint,
      heart_count bigint,
      clap_count bigint,
      thumbs_up_count bigint,
      my_reaction text
    )
    LANGUAGE plpgsql
    SECURITY DEFINER
    SET search_path = pg_catalog, chat, circles, safety
    AS $$
    DECLARE
      v_msg chat.messages%ROWTYPE;
      v_joined_at timestamptz;
    BEGIN
      SELECT *
        INTO v_msg
        FROM chat.messages m
       WHERE m.id = p_msg
         FOR UPDATE;

      IF NOT FOUND OR v_msg.deleted_at IS NOT NULL THEN
        RETURN QUERY SELECT 'not_found'::text, NULL::uuid, 0::bigint,
                            0::bigint, 0::bigint, 0::bigint, NULL::text;
        RETURN;
      END IF;

      SELECT mp.joined_at
        INTO v_joined_at
        FROM circles.membership_periods mp
       WHERE mp.circle_id = v_msg.circle_id
         AND mp.principal_id = p_actor
         AND mp.ended_at IS NULL;

      IF NOT FOUND OR v_msg.created_at < v_joined_at OR safety.is_blocked(p_actor, v_msg.sender_id) THEN
        RETURN QUERY SELECT 'forbidden'::text, v_msg.circle_id, v_msg.version,
                            0::bigint, 0::bigint, 0::bigint, NULL::text;
        RETURN;
      END IF;

      IF p_kind IS NULL THEN
        DELETE FROM chat.reactions r WHERE r.message_id = p_msg AND r.actor_id = p_actor;
      ELSE
        INSERT INTO chat.reactions(id, message_id, actor_id, kind, created_at, updated_at)
        VALUES (gen_random_uuid(), p_msg, p_actor, p_kind, clock_timestamp(), clock_timestamp())
        ON CONFLICT (message_id, actor_id) DO UPDATE
           SET kind = EXCLUDED.kind,
               updated_at = clock_timestamp();
      END IF;

      UPDATE chat.messages m
         SET version = m.version + 1
       WHERE m.id = p_msg;

      RETURN QUERY
      SELECT 'updated'::text,
             v_msg.circle_id,
             v_msg.version + 1,
             COALESCE((SELECT COUNT(*) FROM chat.reactions r WHERE r.message_id = p_msg AND r.kind = 'heart'), 0),
             COALESCE((SELECT COUNT(*) FROM chat.reactions r WHERE r.message_id = p_msg AND r.kind = 'clap'), 0),
             COALESCE((SELECT COUNT(*) FROM chat.reactions r WHERE r.message_id = p_msg AND r.kind = 'thumbs_up'), 0),
             p_kind;
    END;
    $$""")

    op.execute("""CREATE FUNCTION chat.active_recipients_for_message(p_msg uuid)
    RETURNS TABLE(principal_id uuid, circle_id uuid, sender_id uuid)
    LANGUAGE sql
    SECURITY DEFINER
    SET search_path = pg_catalog, chat, circles, safety
    AS $$
      SELECT mp.principal_id, m.circle_id, m.sender_id
        FROM chat.messages m
        JOIN circles.membership_periods mp
          ON mp.circle_id = m.circle_id
         AND mp.ended_at IS NULL
       WHERE m.id = p_msg
         AND m.deleted_at IS NULL
         AND mp.principal_id <> m.sender_id
         AND NOT safety.is_blocked(mp.principal_id, m.sender_id);
    $$""")

    op.execute("""CREATE FUNCTION chat.resolve_report_target(p_msg uuid, p_reporter uuid)
    RETURNS TABLE(found boolean, subject_id uuid)
    LANGUAGE sql
    SECURITY DEFINER
    SET search_path = pg_catalog, chat, circles, safety
    AS $$
      SELECT true, m.sender_id
        FROM chat.messages m
        JOIN circles.membership_periods mp
          ON mp.circle_id = m.circle_id
         AND mp.principal_id = p_reporter
         AND mp.ended_at IS NULL
       WHERE m.id = p_msg
         AND m.deleted_at IS NULL
         AND m.created_at >= mp.joined_at
         AND NOT safety.is_blocked(p_reporter, m.sender_id)
       LIMIT 1;
    $$""")

    for fn in (
        "list_messages(uuid,uuid,integer)",
        "create_message(uuid,uuid,uuid,uuid,text,timestamptz)",
        "delete_message(uuid,uuid)",
        "set_reaction(uuid,uuid,text)",
    ):
        op.execute(f"REVOKE ALL ON FUNCTION chat.{fn} FROM PUBLIC")
        op.execute(f"GRANT EXECUTE ON FUNCTION chat.{fn} TO api")

    op.execute("REVOKE ALL ON FUNCTION chat.resolve_report_target(uuid,uuid) FROM PUBLIC")
    op.execute("GRANT EXECUTE ON FUNCTION chat.resolve_report_target(uuid,uuid) TO api")

    op.execute("REVOKE ALL ON FUNCTION chat.active_recipients_for_message(uuid) FROM PUBLIC")
    op.execute("GRANT EXECUTE ON FUNCTION chat.active_recipients_for_message(uuid) TO worker")


def downgrade() -> None:
    if os.getenv("APP_ENV") != "test":
        raise RuntimeError("disposable test database only")
    for fn in (
        "resolve_report_target(uuid,uuid)",
        "active_recipients_for_message(uuid)",
        "set_reaction(uuid,uuid,text)",
        "delete_message(uuid,uuid)",
        "create_message(uuid,uuid,uuid,uuid,text,timestamptz)",
        "list_messages(uuid,uuid,integer)",
    ):
        op.execute(f"DROP FUNCTION chat.{fn}")
    for name in ("reactions", "messages"):
        op.drop_table(name, schema="chat")
    op.execute("DROP SCHEMA chat")
