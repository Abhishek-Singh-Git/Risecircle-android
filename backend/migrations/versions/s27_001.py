"""Goals schema: goals, goal_revisions, goal_instances, FORCE RLS, and routines."""

import os

import sqlalchemy as sa
from alembic import op

from app.domains.goals.schema_v1 import tables as goal_tables
from app.domains.identity.schema_v1 import tables as identity_tables

revision = "s27_001"
down_revision = "s25_001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("CREATE SCHEMA goals")
    op.execute("REVOKE ALL ON SCHEMA goals FROM PUBLIC")
    op.execute("GRANT USAGE ON SCHEMA goals TO api, worker")

    meta = sa.MetaData()
    identity_tables(meta)
    created = goal_tables(meta)
    for table in created:
        table.create(op.get_bind())

    for table in created:
        op.execute(f"ALTER TABLE goals.{table.name} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE goals.{table.name} FORCE ROW LEVEL SECURITY")
        op.execute(f"REVOKE ALL ON goals.{table.name} FROM PUBLIC, api, worker, restricted_admin")
        op.execute(
            f"CREATE POLICY {table.name}_owner ON goals.{table.name} "
            "FOR ALL TO rise_owner USING (true) WITH CHECK (true)"
        )

    op.execute("""CREATE FUNCTION goals.local_today(p_owner uuid)
    RETURNS date
    LANGUAGE plpgsql
    SECURITY DEFINER
    SET search_path = pg_catalog, profile
    AS $$
    DECLARE
      v_zone text;
    BEGIN
      SELECT zp.zone
        INTO v_zone
        FROM profile.zone_periods zp
       WHERE zp.principal_id = p_owner
         AND zp.effective_to IS NULL
       LIMIT 1;
      v_zone := COALESCE(v_zone, 'UTC');
      RETURN (clock_timestamp() AT TIME ZONE v_zone)::date;
    END;
    $$""")

    op.execute("""CREATE FUNCTION goals.materialize_for_date(p_owner uuid, p_date date)
    RETURNS integer
    LANGUAGE plpgsql
    SECURITY DEFINER
    SET search_path = pg_catalog, goals
    AS $$
    DECLARE
      v_count integer;
    BEGIN
      INSERT INTO goals.goal_instances(
        id, goal_id, owner_id, local_date, target_snapshot, unit_snapshot,
        logged_total, kept, created_at, updated_at
      )
      SELECT gen_random_uuid(),
             g.id,
             g.owner_id,
             p_date,
             rev.daily_target,
             g.unit,
             0,
             false,
             clock_timestamp(),
             clock_timestamp()
        FROM goals.goals g
        JOIN LATERAL (
          SELECT gr.daily_target
            FROM goals.goal_revisions gr
           WHERE gr.goal_id = g.id
             AND gr.owner_id = g.owner_id
             AND gr.effective_date <= p_date
           ORDER BY gr.effective_date DESC
           LIMIT 1
        ) rev ON true
       WHERE g.owner_id = p_owner
         AND g.deleted_at IS NULL
         AND g.created_local_date <= p_date
      ON CONFLICT (goal_id, local_date) DO NOTHING;
      GET DIAGNOSTICS v_count = ROW_COUNT;
      RETURN v_count;
    END;
    $$""")

    op.execute("""CREATE FUNCTION goals.create_goal(
      p_id uuid,
      p_owner uuid,
      p_title text,
      p_target integer,
      p_unit text
    )
    RETURNS TABLE(
      id uuid,
      title text,
      daily_target integer,
      next_day_target integer,
      unit text,
      version bigint,
      created_local_date date,
      created_at timestamptz,
      updated_at timestamptz
    )
    LANGUAGE plpgsql
    SECURITY DEFINER
    SET search_path = pg_catalog, goals
    AS $$
    DECLARE
      v_today date := goals.local_today(p_owner);
      v_now timestamptz := clock_timestamp();
    BEGIN
      INSERT INTO goals.goals(
        id, owner_id, title, unit, version, created_local_date, created_at, updated_at, deleted_at
      ) VALUES (
        p_id, p_owner, p_title, p_unit, 1, v_today, v_now, v_now, NULL
      );

      INSERT INTO goals.goal_revisions(
        id, goal_id, owner_id, effective_date, daily_target, created_at
      ) VALUES (
        gen_random_uuid(), p_id, p_owner, v_today, p_target, v_now
      );

      PERFORM goals.materialize_for_date(p_owner, v_today);

      RETURN QUERY SELECT p_id, p_title, p_target, NULL::integer, p_unit,
                          1::bigint, v_today, v_now, v_now;
    END;
    $$""")

    op.execute("""CREATE FUNCTION goals.list_goals(p_owner uuid)
    RETURNS TABLE(
      id uuid,
      title text,
      daily_target integer,
      next_day_target integer,
      unit text,
      version bigint,
      created_local_date date,
      created_at timestamptz,
      updated_at timestamptz
    )
    LANGUAGE sql
    SECURITY DEFINER
    SET search_path = pg_catalog, goals
    AS $$
      SELECT g.id,
             g.title,
             cur.daily_target,
             nxt.daily_target AS next_day_target,
             g.unit,
             g.version,
             g.created_local_date,
             g.created_at,
             g.updated_at
        FROM goals.goals g
        JOIN LATERAL (
          SELECT gr.daily_target
            FROM goals.goal_revisions gr
           WHERE gr.goal_id = g.id
             AND gr.effective_date <= goals.local_today(p_owner)
           ORDER BY gr.effective_date DESC
           LIMIT 1
        ) cur ON true
        LEFT JOIN goals.goal_revisions nxt
          ON nxt.goal_id = g.id
         AND nxt.effective_date = goals.local_today(p_owner) + 1
       WHERE g.owner_id = p_owner
         AND g.deleted_at IS NULL
       ORDER BY g.created_at ASC, g.id ASC;
    $$""")

    op.execute("""CREATE FUNCTION goals.get_goal(p_id uuid, p_owner uuid)
    RETURNS TABLE(
      id uuid,
      title text,
      daily_target integer,
      next_day_target integer,
      unit text,
      version bigint,
      created_local_date date,
      created_at timestamptz,
      updated_at timestamptz
    )
    LANGUAGE sql
    SECURITY DEFINER
    SET search_path = pg_catalog, goals
    AS $$
      SELECT g.id,
             g.title,
             cur.daily_target,
             nxt.daily_target AS next_day_target,
             g.unit,
             g.version,
             g.created_local_date,
             g.created_at,
             g.updated_at
        FROM goals.goals g
        JOIN LATERAL (
          SELECT gr.daily_target
            FROM goals.goal_revisions gr
           WHERE gr.goal_id = g.id
             AND gr.effective_date <= goals.local_today(p_owner)
           ORDER BY gr.effective_date DESC
           LIMIT 1
        ) cur ON true
        LEFT JOIN goals.goal_revisions nxt
          ON nxt.goal_id = g.id
         AND nxt.effective_date = goals.local_today(p_owner) + 1
       WHERE g.id = p_id
         AND g.owner_id = p_owner
         AND g.deleted_at IS NULL;
    $$""")

    op.execute("""CREATE FUNCTION goals.update_goal(
      p_id uuid,
      p_owner uuid,
      p_title text,
      p_target integer,
      p_version bigint
    )
    RETURNS TABLE(
      outcome text,
      id uuid,
      title text,
      daily_target integer,
      next_day_target integer,
      unit text,
      version bigint,
      created_local_date date,
      created_at timestamptz,
      updated_at timestamptz
    )
    LANGUAGE plpgsql
    SECURITY DEFINER
    SET search_path = pg_catalog, goals
    AS $$
    DECLARE
      v_goal goals.goals%ROWTYPE;
      v_today date := goals.local_today(p_owner);
    BEGIN
      SELECT *
        INTO v_goal
        FROM goals.goals g
       WHERE g.id = p_id
         AND g.owner_id = p_owner
         AND g.deleted_at IS NULL
         FOR UPDATE;

      IF NOT FOUND THEN
        RETURN QUERY SELECT 'not_found'::text, NULL::uuid, NULL::text, NULL::integer,
                            NULL::integer, NULL::text, 0::bigint, NULL::date,
                            NULL::timestamptz, NULL::timestamptz;
        RETURN;
      END IF;

      IF v_goal.version <> p_version THEN
        RETURN QUERY SELECT 'conflict'::text, NULL::uuid, NULL::text, NULL::integer,
                            NULL::integer, NULL::text, 0::bigint, NULL::date,
                            NULL::timestamptz, NULL::timestamptz;
        RETURN;
      END IF;

      UPDATE goals.goals g
         SET title = COALESCE(p_title, g.title),
             version = g.version + 1,
             updated_at = clock_timestamp()
       WHERE g.id = p_id;

      IF p_target IS NOT NULL THEN
        INSERT INTO goals.goal_revisions(
          id, goal_id, owner_id, effective_date, daily_target, created_at
        ) VALUES (
          gen_random_uuid(), p_id, p_owner, v_today + 1, p_target, clock_timestamp()
        )
        ON CONFLICT (goal_id, effective_date) DO UPDATE
           SET daily_target = EXCLUDED.daily_target;
      END IF;

      RETURN QUERY
      SELECT 'updated'::text, gg.id, gg.title, gg.daily_target, gg.next_day_target,
             gg.unit, gg.version, gg.created_local_date, gg.created_at, gg.updated_at
        FROM goals.get_goal(p_id, p_owner) gg;
    END;
    $$""")

    op.execute("""CREATE FUNCTION goals.delete_goal(p_id uuid, p_owner uuid)
    RETURNS boolean
    LANGUAGE plpgsql
    SECURITY DEFINER
    SET search_path = pg_catalog, goals
    AS $$
    BEGIN
      UPDATE goals.goals g
         SET deleted_at = clock_timestamp(),
             version = g.version + 1,
             updated_at = clock_timestamp()
       WHERE g.id = p_id
         AND g.owner_id = p_owner
         AND g.deleted_at IS NULL;
      RETURN FOUND;
    END;
    $$""")

    op.execute("""CREATE FUNCTION goals.get_today(p_owner uuid)
    RETURNS TABLE(
      id uuid,
      goal_id uuid,
      title text,
      local_date date,
      target_snapshot integer,
      unit_snapshot text,
      logged_total integer,
      kept boolean
    )
    LANGUAGE plpgsql
    SECURITY DEFINER
    SET search_path = pg_catalog, goals
    AS $$
    DECLARE
      v_today date := goals.local_today(p_owner);
    BEGIN
      PERFORM goals.materialize_for_date(p_owner, v_today);
      RETURN QUERY
      SELECT gi.id,
             gi.goal_id,
             g.title,
             gi.local_date,
             gi.target_snapshot,
             gi.unit_snapshot,
             gi.logged_total,
             gi.kept
        FROM goals.goal_instances gi
        JOIN goals.goals g ON g.id = gi.goal_id
       WHERE gi.owner_id = p_owner
         AND gi.local_date = v_today
         AND g.deleted_at IS NULL
       ORDER BY g.created_at ASC, g.id ASC;
    END;
    $$""")

    op.execute("""CREATE FUNCTION goals.materialize_active_owners_today(p_limit integer)
    RETURNS integer
    LANGUAGE plpgsql
    SECURITY DEFINER
    SET search_path = pg_catalog, goals, identity
    AS $$
    DECLARE
      v_owner uuid;
      v_total integer := 0;
    BEGIN
      FOR v_owner IN
        SELECT DISTINCT g.owner_id
          FROM goals.goals g
          JOIN identity.principals p ON p.id = g.owner_id
         WHERE g.deleted_at IS NULL
           AND p.state = 'active'
         LIMIT LEAST(GREATEST(p_limit, 1), 500)
      LOOP
        v_total := v_total + goals.materialize_for_date(v_owner, goals.local_today(v_owner));
      END LOOP;
      RETURN v_total;
    END;
    $$""")

    for fn in (
        "local_today(uuid)",
        "create_goal(uuid,uuid,text,integer,text)",
        "list_goals(uuid)",
        "get_goal(uuid,uuid)",
        "update_goal(uuid,uuid,text,integer,bigint)",
        "delete_goal(uuid,uuid)",
        "get_today(uuid)",
    ):
        op.execute(f"REVOKE ALL ON FUNCTION goals.{fn} FROM PUBLIC")
        op.execute(f"GRANT EXECUTE ON FUNCTION goals.{fn} TO api")

    for fn in (
        "materialize_for_date(uuid,date)",
        "materialize_active_owners_today(integer)",
    ):
        op.execute(f"REVOKE ALL ON FUNCTION goals.{fn} FROM PUBLIC")
        op.execute(f"GRANT EXECUTE ON FUNCTION goals.{fn} TO worker")


def downgrade() -> None:
    if os.getenv("APP_ENV") != "test":
        raise RuntimeError("disposable test database only")
    for fn in (
        "materialize_active_owners_today(integer)",
        "get_today(uuid)",
        "delete_goal(uuid,uuid)",
        "update_goal(uuid,uuid,text,integer,bigint)",
        "get_goal(uuid,uuid)",
        "list_goals(uuid)",
        "create_goal(uuid,uuid,text,integer,text)",
        "materialize_for_date(uuid,date)",
        "local_today(uuid)",
    ):
        op.execute(f"DROP FUNCTION goals.{fn}")
    for name in ("goal_instances", "goal_revisions", "goals"):
        op.drop_table(name, schema="goals")
    op.execute("DROP SCHEMA goals")
