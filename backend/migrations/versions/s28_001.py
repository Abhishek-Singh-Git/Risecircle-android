"""Activity schema: activity_logs, FORCE RLS, and atomic instance recalculation."""

import os

import sqlalchemy as sa
from alembic import op

from app.domains.activity.schema_v1 import tables as activity_tables
from app.domains.goals.schema_v1 import tables as goal_tables
from app.domains.identity.schema_v1 import tables as identity_tables

revision = "s28_001"
down_revision = "s27_001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("CREATE SCHEMA activity")
    op.execute("REVOKE ALL ON SCHEMA activity FROM PUBLIC")
    op.execute("GRANT USAGE ON SCHEMA activity TO api, worker")

    meta = sa.MetaData()
    identity_tables(meta)
    goal_tables(meta)
    created = activity_tables(meta)
    for table in created:
        table.create(op.get_bind())

    for table in created:
        op.execute(f"ALTER TABLE activity.{table.name} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE activity.{table.name} FORCE ROW LEVEL SECURITY")
        op.execute(
            f"REVOKE ALL ON activity.{table.name} FROM PUBLIC, api, worker, restricted_admin"
        )
        op.execute(
            f"CREATE POLICY {table.name}_owner ON activity.{table.name} "
            "FOR ALL TO rise_owner USING (true) WITH CHECK (true)"
        )

    op.execute("""CREATE FUNCTION activity.recalc_instance(p_instance uuid)
    RETURNS TABLE(logged_total integer, kept boolean)
    LANGUAGE plpgsql
    SECURITY DEFINER
    SET search_path = pg_catalog, activity, goals
    AS $$
    DECLARE
      v_sum integer;
      v_target integer;
      v_kept boolean;
    BEGIN
      SELECT COALESCE(SUM(al.amount), 0)::integer
        INTO v_sum
        FROM activity.activity_logs al
       WHERE al.instance_id = p_instance
         AND al.deleted_at IS NULL;

      SELECT gi.target_snapshot
        INTO v_target
        FROM goals.goal_instances gi
       WHERE gi.id = p_instance;

      v_kept := (v_sum >= v_target);
      UPDATE goals.goal_instances gi
         SET logged_total = v_sum,
             kept = v_kept,
             updated_at = clock_timestamp()
       WHERE gi.id = p_instance;

      RETURN QUERY SELECT v_sum, v_kept;
    END;
    $$""")

    op.execute("""CREATE FUNCTION activity.create_log(
      p_id uuid,
      p_owner uuid,
      p_goal uuid,
      p_client_uuid uuid,
      p_amount integer,
      p_date date
    )
    RETURNS TABLE(
      outcome text,
      id uuid,
      goal_id uuid,
      instance_id uuid,
      client_uuid uuid,
      local_date date,
      amount integer,
      version bigint,
      logged_at timestamptz,
      updated_at timestamptz,
      instance_logged_total integer,
      instance_kept boolean
    )
    LANGUAGE plpgsql
    SECURITY DEFINER
    SET search_path = pg_catalog, activity, goals
    AS $$
    DECLARE
      v_existing activity.activity_logs%ROWTYPE;
      v_today date;
      v_inst goals.goal_instances%ROWTYPE;
      v_now timestamptz := clock_timestamp();
      v_sum integer;
      v_kept boolean;
    BEGIN
      IF NOT EXISTS (
        SELECT 1 FROM goals.goals g
         WHERE g.id = p_goal AND g.owner_id = p_owner AND g.deleted_at IS NULL
      ) THEN
        RETURN QUERY SELECT 'not_found'::text, NULL::uuid, NULL::uuid, NULL::uuid,
                            NULL::uuid, NULL::date, 0::integer, 0::bigint,
                            v_now, v_now, 0::integer, false;
        RETURN;
      END IF;

      SELECT *
        INTO v_existing
        FROM activity.activity_logs al
       WHERE al.owner_id = p_owner
         AND al.client_uuid = p_client_uuid;

      IF FOUND THEN
        IF v_existing.goal_id <> p_goal
           OR v_existing.amount <> p_amount
           OR v_existing.local_date <> p_date
           OR v_existing.deleted_at IS NOT NULL THEN
          RETURN QUERY SELECT 'conflict'::text, NULL::uuid, NULL::uuid, NULL::uuid,
                              NULL::uuid, NULL::date, 0::integer, 0::bigint,
                              v_now, v_now, 0::integer, false;
          RETURN;
        END IF;
        SELECT gi.logged_total, gi.kept
          INTO v_sum, v_kept
          FROM goals.goal_instances gi
         WHERE gi.id = v_existing.instance_id;
        RETURN QUERY SELECT 'existing'::text, v_existing.id, v_existing.goal_id,
                            v_existing.instance_id, v_existing.client_uuid,
                            v_existing.local_date, v_existing.amount, v_existing.version,
                            v_existing.logged_at, v_existing.updated_at, v_sum, v_kept;
        RETURN;
      END IF;

      v_today := goals.local_today(p_owner);
      IF p_date <> v_today THEN
        RETURN QUERY SELECT 'date_mismatch'::text, NULL::uuid, NULL::uuid, NULL::uuid,
                            NULL::uuid, NULL::date, 0::integer, 0::bigint,
                            v_now, v_now, 0::integer, false;
        RETURN;
      END IF;

      PERFORM goals.materialize_for_date(p_owner, v_today);

      SELECT *
        INTO v_inst
        FROM goals.goal_instances gi
       WHERE gi.goal_id = p_goal
         AND gi.owner_id = p_owner
         AND gi.local_date = v_today
         FOR UPDATE;

      INSERT INTO activity.activity_logs(
        id, owner_id, goal_id, instance_id, client_uuid, local_date,
        amount, version, logged_at, updated_at, deleted_at
      ) VALUES (
        p_id, p_owner, p_goal, v_inst.id, p_client_uuid, v_today,
        p_amount, 1, v_now, v_now, NULL
      );

      SELECT r.logged_total, r.kept
        INTO v_sum, v_kept
        FROM activity.recalc_instance(v_inst.id) r;

      RETURN QUERY SELECT 'created'::text, p_id, p_goal, v_inst.id, p_client_uuid,
                          v_today, p_amount, 1::bigint, v_now, v_now, v_sum, v_kept;
    END;
    $$""")

    op.execute("""CREATE FUNCTION activity.patch_log(
      p_id uuid,
      p_owner uuid,
      p_amount integer,
      p_version bigint
    )
    RETURNS TABLE(
      outcome text,
      id uuid,
      goal_id uuid,
      instance_id uuid,
      client_uuid uuid,
      local_date date,
      amount integer,
      version bigint,
      logged_at timestamptz,
      updated_at timestamptz,
      instance_logged_total integer,
      instance_kept boolean
    )
    LANGUAGE plpgsql
    SECURITY DEFINER
    SET search_path = pg_catalog, activity, goals
    AS $$
    DECLARE
      v_log activity.activity_logs%ROWTYPE;
      v_now timestamptz := clock_timestamp();
      v_sum integer;
      v_kept boolean;
    BEGIN
      SELECT *
        INTO v_log
        FROM activity.activity_logs al
       WHERE al.id = p_id
         AND al.owner_id = p_owner
         AND al.deleted_at IS NULL
         FOR UPDATE;

      IF NOT FOUND THEN
        RETURN QUERY SELECT 'not_found'::text, NULL::uuid, NULL::uuid, NULL::uuid,
                            NULL::uuid, NULL::date, 0::integer, 0::bigint,
                            v_now, v_now, 0::integer, false;
        RETURN;
      END IF;

      IF NOT EXISTS (
        SELECT 1 FROM goals.goals g
         WHERE g.id = v_log.goal_id AND g.owner_id = p_owner AND g.deleted_at IS NULL
      ) THEN
        RETURN QUERY SELECT 'not_found'::text, NULL::uuid, NULL::uuid, NULL::uuid,
                            NULL::uuid, NULL::date, 0::integer, 0::bigint,
                            v_now, v_now, 0::integer, false;
        RETURN;
      END IF;

      IF v_now >= (v_log.logged_at + interval '24 hours') THEN
        RETURN QUERY SELECT 'cutoff_expired'::text, NULL::uuid, NULL::uuid, NULL::uuid,
                            NULL::uuid, NULL::date, 0::integer, 0::bigint,
                            v_now, v_now, 0::integer, false;
        RETURN;
      END IF;

      IF v_log.version <> p_version THEN
        RETURN QUERY SELECT 'conflict'::text, NULL::uuid, NULL::uuid, NULL::uuid,
                            NULL::uuid, NULL::date, 0::integer, 0::bigint,
                            v_now, v_now, 0::integer, false;
        RETURN;
      END IF;

      PERFORM 1
        FROM goals.goal_instances gi
       WHERE gi.id = v_log.instance_id
         FOR UPDATE;

      UPDATE activity.activity_logs al
         SET amount = p_amount,
             version = al.version + 1,
             updated_at = v_now
       WHERE al.id = p_id;

      SELECT r.logged_total, r.kept
        INTO v_sum, v_kept
        FROM activity.recalc_instance(v_log.instance_id) r;

      RETURN QUERY SELECT 'updated'::text, v_log.id, v_log.goal_id, v_log.instance_id,
                          v_log.client_uuid, v_log.local_date, p_amount,
                          v_log.version + 1, v_log.logged_at, v_now, v_sum, v_kept;
    END;
    $$""")

    op.execute("""CREATE FUNCTION activity.delete_log(p_id uuid, p_owner uuid)
    RETURNS TABLE(
      outcome text,
      goal_id uuid,
      local_date date,
      version bigint,
      instance_logged_total integer,
      instance_kept boolean
    )
    LANGUAGE plpgsql
    SECURITY DEFINER
    SET search_path = pg_catalog, activity, goals
    AS $$
    DECLARE
      v_log activity.activity_logs%ROWTYPE;
      v_sum integer;
      v_kept boolean;
    BEGIN
      SELECT *
        INTO v_log
        FROM activity.activity_logs al
       WHERE al.id = p_id
         AND al.owner_id = p_owner
         AND al.deleted_at IS NULL
         FOR UPDATE;

      IF NOT FOUND THEN
        RETURN QUERY SELECT 'not_found'::text, NULL::uuid, NULL::date, 0::bigint,
                            0::integer, false;
        RETURN;
      END IF;

      PERFORM 1
        FROM goals.goal_instances gi
       WHERE gi.id = v_log.instance_id
         FOR UPDATE;

      UPDATE activity.activity_logs al
         SET deleted_at = clock_timestamp(),
             version = al.version + 1,
             updated_at = clock_timestamp()
       WHERE al.id = p_id;

      SELECT r.logged_total, r.kept
        INTO v_sum, v_kept
        FROM activity.recalc_instance(v_log.instance_id) r;

      RETURN QUERY SELECT 'deleted'::text, v_log.goal_id, v_log.local_date,
                          v_log.version + 1, v_sum, v_kept;
    END;
    $$""")

    op.execute("""CREATE FUNCTION activity.list_feed(
      p_owner uuid,
      p_date date,
      p_limit integer
    )
    RETURNS TABLE(
      id uuid,
      goal_id uuid,
      goal_title text,
      unit text,
      local_date date,
      amount integer,
      version bigint,
      logged_at timestamptz
    )
    LANGUAGE sql
    SECURITY DEFINER
    SET search_path = pg_catalog, activity, goals
    AS $$
      SELECT al.id,
             al.goal_id,
             g.title AS goal_title,
             g.unit,
             al.local_date,
             al.amount,
             al.version,
             al.logged_at
        FROM activity.activity_logs al
        JOIN goals.goals g ON g.id = al.goal_id
       WHERE al.owner_id = p_owner
         AND al.local_date = p_date
         AND al.deleted_at IS NULL
         AND g.deleted_at IS NULL
       ORDER BY al.logged_at DESC, al.id ASC
       LIMIT LEAST(GREATEST(p_limit, 1), 100);
    $$""")

    for fn in (
        "create_log(uuid,uuid,uuid,uuid,integer,date)",
        "patch_log(uuid,uuid,integer,bigint)",
        "delete_log(uuid,uuid)",
        "list_feed(uuid,date,integer)",
    ):
        op.execute(f"REVOKE ALL ON FUNCTION activity.{fn} FROM PUBLIC")
        op.execute(f"GRANT EXECUTE ON FUNCTION activity.{fn} TO api")

    op.execute("REVOKE ALL ON FUNCTION activity.recalc_instance(uuid) FROM PUBLIC")


def downgrade() -> None:
    if os.getenv("APP_ENV") != "test":
        raise RuntimeError("disposable test database only")
    for fn in (
        "list_feed(uuid,date,integer)",
        "delete_log(uuid,uuid)",
        "patch_log(uuid,uuid,integer,bigint)",
        "create_log(uuid,uuid,uuid,uuid,integer,date)",
        "recalc_instance(uuid)",
    ):
        op.execute(f"DROP FUNCTION activity.{fn}")
    op.drop_table("activity_logs", schema="activity")
    op.execute("DROP SCHEMA activity")
