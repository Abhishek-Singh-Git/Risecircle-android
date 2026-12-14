"""Goals streaks schema: goal_days, streak_state, FORCE RLS, and reconciliation."""

import os

import sqlalchemy as sa
from alembic import op

from app.domains.goals.schema_v1 import tables as goal_tables
from app.domains.goals.streaks.schema_v1 import tables as streak_tables
from app.domains.identity.schema_v1 import tables as identity_tables

revision = "s30_001"
down_revision = "s28_001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    meta = sa.MetaData()
    identity_tables(meta)
    goal_tables(meta)
    created = streak_tables(meta)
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

    op.execute("""CREATE FUNCTION goals.reconcile_goal_streaks(p_goal uuid)
    RETURNS TABLE(current_streak integer, projection_version bigint)
    LANGUAGE plpgsql
    SECURITY DEFINER
    SET search_path = pg_catalog, goals
    AS $$
    DECLARE
      v_goal goals.goals%ROWTYPE;
      v_today date;
      v_cursor date;
      v_streak integer := 0;
      v_today_kept boolean := false;
      v_day_kept boolean;
      v_ver bigint;
    BEGIN
      SELECT *
        INTO v_goal
        FROM goals.goals g
       WHERE g.id = p_goal
         AND g.deleted_at IS NULL
         FOR UPDATE;

      IF NOT FOUND THEN
        RETURN QUERY SELECT 0::integer, 1::bigint;
        RETURN;
      END IF;

      v_today := goals.local_today(v_goal.owner_id);

      INSERT INTO goals.goal_days(
        goal_id, owner_id, local_date, kept, logged_total,
        target_snapshot, revision, dirty, updated_at
      )
      SELECT gi.goal_id, gi.owner_id, gi.local_date, gi.kept, gi.logged_total,
             gi.target_snapshot, 1, false, clock_timestamp()
        FROM goals.goal_instances gi
       WHERE gi.goal_id = p_goal
         AND gi.local_date <= v_today
      ON CONFLICT (goal_id, local_date) DO UPDATE
         SET kept = EXCLUDED.kept,
             logged_total = EXCLUDED.logged_total,
             target_snapshot = EXCLUDED.target_snapshot,
             revision = goals.goal_days.revision + 1,
             dirty = false,
             updated_at = clock_timestamp();

      v_cursor := v_today - 1;
      WHILE v_cursor >= v_goal.created_local_date LOOP
        SELECT gd.kept
          INTO v_day_kept
          FROM goals.goal_days gd
         WHERE gd.goal_id = p_goal
           AND gd.local_date = v_cursor;
        EXIT WHEN NOT FOUND OR NOT v_day_kept;
        v_streak := v_streak + 1;
        v_cursor := v_cursor - 1;
      END LOOP;

      SELECT gd.kept
        INTO v_today_kept
        FROM goals.goal_days gd
       WHERE gd.goal_id = p_goal
         AND gd.local_date = v_today;

      IF FOUND AND v_today_kept THEN
        v_streak := v_streak + 1;
      END IF;

      INSERT INTO goals.streak_state(
        goal_id, owner_id, current_streak, last_streak_update_date,
        projection_version, updated_at
      ) VALUES (
        p_goal, v_goal.owner_id, v_streak,
        CASE WHEN v_today_kept THEN v_today ELSE v_today - 1 END,
        1, clock_timestamp()
      )
      ON CONFLICT (goal_id) DO UPDATE
         SET current_streak = EXCLUDED.current_streak,
             last_streak_update_date = EXCLUDED.last_streak_update_date,
             projection_version = goals.streak_state.projection_version + 1,
             updated_at = clock_timestamp()
      RETURNING goals.streak_state.projection_version INTO v_ver;

      RETURN QUERY SELECT v_streak, v_ver;
    END;
    $$""")

    op.execute("""CREATE FUNCTION goals.reconcile_and_get_streak(p_goal uuid, p_owner uuid)
    RETURNS TABLE(found boolean, current_streak integer, projection_version bigint)
    LANGUAGE plpgsql
    SECURITY DEFINER
    SET search_path = pg_catalog, goals
    AS $$
    DECLARE
      v_res record;
    BEGIN
      IF NOT EXISTS (
        SELECT 1 FROM goals.goals g
         WHERE g.id = p_goal AND g.owner_id = p_owner AND g.deleted_at IS NULL
      ) THEN
        RETURN QUERY SELECT false, 0::integer, 1::bigint;
        RETURN;
      END IF;
      SELECT * INTO v_res FROM goals.reconcile_goal_streaks(p_goal);
      RETURN QUERY SELECT true, v_res.current_streak, v_res.projection_version;
    END;
    $$""")

    op.execute("""CREATE FUNCTION goals.list_history(
      p_goal uuid,
      p_owner uuid,
      p_limit integer
    )
    RETURNS TABLE(
      local_date date,
      kept boolean,
      logged_total integer,
      target_snapshot integer,
      closed boolean
    )
    LANGUAGE sql
    SECURITY DEFINER
    SET search_path = pg_catalog, goals
    AS $$
      SELECT gd.local_date,
             gd.kept,
             gd.logged_total,
             gd.target_snapshot,
             (gd.local_date < goals.local_today(p_owner)) AS closed
        FROM goals.goal_days gd
        JOIN goals.goals g ON g.id = gd.goal_id
       WHERE gd.goal_id = p_goal
         AND gd.owner_id = p_owner
         AND g.deleted_at IS NULL
       ORDER BY gd.local_date DESC
       LIMIT LEAST(GREATEST(p_limit, 1), 90);
    $$""")

    op.execute("""CREATE FUNCTION goals.reconcile_goal_by_log(p_log uuid)
    RETURNS void
    LANGUAGE plpgsql
    SECURITY DEFINER
    SET search_path = pg_catalog, goals, activity
    AS $$
    DECLARE
      v_goal uuid;
    BEGIN
      SELECT al.goal_id INTO v_goal FROM activity.activity_logs al WHERE al.id = p_log;
      IF FOUND THEN
        PERFORM goals.reconcile_goal_streaks(v_goal);
      END IF;
    END;
    $$""")

    for fn in (
        "reconcile_and_get_streak(uuid,uuid)",
        "list_history(uuid,uuid,integer)",
    ):
        op.execute(f"REVOKE ALL ON FUNCTION goals.{fn} FROM PUBLIC")
        op.execute(f"GRANT EXECUTE ON FUNCTION goals.{fn} TO api")

    op.execute("REVOKE ALL ON FUNCTION goals.reconcile_goal_streaks(uuid) FROM PUBLIC")
    op.execute("GRANT EXECUTE ON FUNCTION goals.reconcile_goal_streaks(uuid) TO worker")
    op.execute("REVOKE ALL ON FUNCTION goals.reconcile_goal_by_log(uuid) FROM PUBLIC")
    op.execute("GRANT EXECUTE ON FUNCTION goals.reconcile_goal_by_log(uuid) TO worker")


def downgrade() -> None:
    if os.getenv("APP_ENV") != "test":
        raise RuntimeError("disposable test database only")
    for fn in (
        "reconcile_goal_by_log(uuid)",
        "list_history(uuid,uuid,integer)",
        "reconcile_and_get_streak(uuid,uuid)",
        "reconcile_goal_streaks(uuid)",
    ):
        op.execute(f"DROP FUNCTION goals.{fn}")
    for name in ("streak_state", "goal_days"):
        op.drop_table(name, schema="goals")
