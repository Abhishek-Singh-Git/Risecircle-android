"""Sync schema: stream_heads, stream_changes, FORCE RLS, and recovery routines."""

import os

import sqlalchemy as sa
from alembic import op

from app.domains.sync.schema_v1 import tables as sync_tables

revision = "s24_001"
down_revision = "s23_001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("CREATE SCHEMA sync")
    op.execute("REVOKE ALL ON SCHEMA sync FROM PUBLIC")
    op.execute("GRANT USAGE ON SCHEMA sync TO api, worker")

    meta = sa.MetaData()
    created = sync_tables(meta)
    meta.create_all(op.get_bind())

    for table in created:
        op.execute(f"ALTER TABLE sync.{table.name} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE sync.{table.name} FORCE ROW LEVEL SECURITY")
        op.execute(f"REVOKE ALL ON sync.{table.name} FROM PUBLIC, api, worker, restricted_admin")
        op.execute(
            f"CREATE POLICY {table.name}_owner ON sync.{table.name} "
            "FOR ALL TO rise_owner USING (true) WITH CHECK (true)"
        )

    op.execute("""CREATE FUNCTION sync.can_access_stream(
      p_user uuid,
      p_type text,
      p_id uuid
    )
    RETURNS boolean
    LANGUAGE plpgsql
    SECURITY DEFINER
    SET search_path = pg_catalog, identity, circles
    AS $$
    BEGIN
      IF NOT EXISTS (
        SELECT 1 FROM identity.principals p WHERE p.id = p_user AND p.state = 'active'
      ) THEN
        RETURN false;
      END IF;
      IF p_type = 'user' THEN
        RETURN p_id = p_user;
      ELSIF p_type = 'circle' THEN
        RETURN EXISTS (
          SELECT 1
            FROM circles.membership_periods mp
           WHERE mp.circle_id = p_id
             AND mp.principal_id = p_user
             AND mp.ended_at IS NULL
        );
      END IF;
      RETURN false;
    END;
    $$""")

    op.execute("""CREATE FUNCTION sync.append_change(
      p_type text,
      p_id uuid,
      p_event uuid,
      p_kind text,
      p_res uuid,
      p_actor uuid,
      p_payload jsonb,
      p_ttl integer DEFAULT 86400
    )
    RETURNS bigint
    LANGUAGE plpgsql
    SECURITY DEFINER
    SET search_path = pg_catalog, sync
    AS $$
    DECLARE
      v_existing bigint;
      v_seq bigint;
    BEGIN
      SELECT sc.seq
        INTO v_existing
        FROM sync.stream_changes sc
       WHERE sc.stream_type = p_type
         AND sc.stream_id = p_id
         AND sc.event_id = p_event;
      IF FOUND THEN
        RETURN v_existing;
      END IF;

      INSERT INTO sync.stream_heads(stream_type, stream_id, head_seq, min_retained_seq, updated_at)
      VALUES (p_type, p_id, 1, 1, clock_timestamp())
      ON CONFLICT (stream_type, stream_id) DO UPDATE
         SET head_seq = sync.stream_heads.head_seq + 1,
             updated_at = clock_timestamp()
      RETURNING sync.stream_heads.head_seq INTO v_seq;

      INSERT INTO sync.stream_changes(
        id, stream_type, stream_id, seq, event_id, event_kind,
        resource_id, actor_id, payload, created_at, expires_at
      ) VALUES (
        gen_random_uuid(), p_type, p_id, v_seq, p_event, p_kind,
        p_res, p_actor, p_payload, clock_timestamp(),
        clock_timestamp() + make_interval(secs => GREATEST(p_ttl, 60))
      );
      RETURN v_seq;
    END;
    $$""")

    op.execute("""CREATE FUNCTION sync.read_changes(
      p_user uuid,
      p_type text,
      p_id uuid,
      p_cursor bigint,
      p_limit integer
    )
    RETURNS TABLE(
      snapshot_required boolean,
      head_seq bigint,
      seq bigint,
      event_id uuid,
      event_kind text,
      resource_id uuid,
      payload jsonb,
      created_at timestamptz
    )
    LANGUAGE plpgsql
    SECURITY DEFINER
    SET search_path = pg_catalog, sync, safety, circles
    AS $$
    DECLARE
      v_head bigint := 0;
      v_min bigint := 1;
      v_joined_at timestamptz;
    BEGIN
      SELECT sh.head_seq, sh.min_retained_seq
        INTO v_head, v_min
        FROM sync.stream_heads sh
       WHERE sh.stream_type = p_type
         AND sh.stream_id = p_id;

      IF NOT FOUND THEN
        RETURN;
      END IF;

      IF p_cursor < 0 OR p_cursor > v_head OR (v_head > 0 AND p_cursor < v_min - 1) THEN
        RETURN QUERY SELECT true, v_head, NULL::bigint, NULL::uuid, NULL::text,
                            NULL::uuid, NULL::jsonb, NULL::timestamptz;
        RETURN;
      END IF;

      IF p_type = 'circle' THEN
        SELECT mp.joined_at
          INTO v_joined_at
          FROM circles.membership_periods mp
         WHERE mp.circle_id = p_id
           AND mp.principal_id = p_user
           AND mp.ended_at IS NULL;
        IF v_joined_at IS NOT NULL AND EXISTS (
          SELECT 1
            FROM sync.stream_changes sc
           WHERE sc.stream_type = p_type
             AND sc.stream_id = p_id
             AND sc.seq > p_cursor
             AND sc.created_at < v_joined_at
        ) THEN
          RETURN QUERY SELECT true, v_head, NULL::bigint, NULL::uuid, NULL::text,
                              NULL::uuid, NULL::jsonb, NULL::timestamptz;
          RETURN;
        END IF;
      END IF;

      IF EXISTS (
        SELECT 1
          FROM sync.stream_changes sc
         WHERE sc.stream_type = p_type
           AND sc.stream_id = p_id
           AND sc.seq > p_cursor
           AND sc.expires_at <= clock_timestamp()
      ) THEN
        RETURN QUERY SELECT true, v_head, NULL::bigint, NULL::uuid, NULL::text,
                            NULL::uuid, NULL::jsonb, NULL::timestamptz;
        RETURN;
      END IF;

      RETURN QUERY
      SELECT false,
             v_head,
             sc.seq,
             sc.event_id,
             sc.event_kind,
             sc.resource_id,
             sc.payload,
             sc.created_at
        FROM sync.stream_changes sc
       WHERE sc.stream_type = p_type
         AND sc.stream_id = p_id
         AND sc.seq > p_cursor
         AND sc.expires_at > clock_timestamp()
         AND (sc.actor_id IS NULL OR NOT safety.is_blocked(p_user, sc.actor_id))
       ORDER BY sc.seq ASC
       LIMIT LEAST(GREATEST(p_limit, 1), 100);

      IF NOT FOUND AND p_cursor = v_head THEN
        RETURN QUERY SELECT false, v_head, NULL::bigint, NULL::uuid, NULL::text,
                            NULL::uuid, NULL::jsonb, NULL::timestamptz;
      END IF;
    END;
    $$""")

    op.execute("""CREATE FUNCTION sync.head_seq(p_type text, p_id uuid)
    RETURNS bigint
    LANGUAGE sql
    SECURITY DEFINER
    SET search_path = pg_catalog, sync
    AS $$
      SELECT COALESCE(
        (SELECT sh.head_seq FROM sync.stream_heads sh
          WHERE sh.stream_type = p_type AND sh.stream_id = p_id),
        0::bigint
      );
    $$""")

    op.execute("REVOKE ALL ON FUNCTION sync.head_seq(text,uuid) FROM PUBLIC")
    op.execute("GRANT EXECUTE ON FUNCTION sync.head_seq(text,uuid) TO api")

    op.execute("REVOKE ALL ON FUNCTION sync.can_access_stream(uuid,text,uuid) FROM PUBLIC")
    op.execute("GRANT EXECUTE ON FUNCTION sync.can_access_stream(uuid,text,uuid) TO api, worker")

    op.execute(
        "REVOKE ALL ON FUNCTION sync.append_change("
        "text,uuid,uuid,text,uuid,uuid,jsonb,integer) FROM PUBLIC"
    )
    op.execute(
        "GRANT EXECUTE ON FUNCTION sync.append_change("
        "text,uuid,uuid,text,uuid,uuid,jsonb,integer) TO api, worker"
    )

    op.execute("REVOKE ALL ON FUNCTION sync.read_changes(uuid,text,uuid,bigint,integer) FROM PUBLIC")
    op.execute("GRANT EXECUTE ON FUNCTION sync.read_changes(uuid,text,uuid,bigint,integer) TO api")


def downgrade() -> None:
    if os.getenv("APP_ENV") != "test":
        raise RuntimeError("disposable test database only")
    for fn in (
        "head_seq(text,uuid)",
        "read_changes(uuid,text,uuid,bigint,integer)",
        "append_change(text,uuid,uuid,text,uuid,uuid,jsonb,integer)",
        "can_access_stream(uuid,text,uuid)",
    ):
        op.execute(f"DROP FUNCTION sync.{fn}")
    for name in ("stream_changes", "stream_heads"):
        op.drop_table(name, schema="sync")
    op.execute("DROP SCHEMA sync")
