"""Partners schema: availability, assignments, helper_day_load, FORCE RLS, and rotation."""

import os

import sqlalchemy as sa
from alembic import op

from app.domains.circles.schema_v1 import tables as circle_tables
from app.domains.consent.schema_v1 import tables as consent_tables
from app.domains.identity.schema_v1 import tables as identity_tables
from app.domains.partners.schema_v1 import tables as partner_tables

revision = "s34_001"
down_revision = "s32_001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("CREATE SCHEMA partners")
    op.execute("REVOKE ALL ON SCHEMA partners FROM PUBLIC")
    op.execute("GRANT USAGE ON SCHEMA partners TO api, worker")

    meta = sa.MetaData()
    identity_tables(meta)
    circle_tables(meta)
    consent_tables(meta)
    created = partner_tables(meta)
    for table in created:
        table.create(op.get_bind())

    for table in created:
        op.execute(f"ALTER TABLE partners.{table.name} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE partners.{table.name} FORCE ROW LEVEL SECURITY")
        op.execute(
            f"REVOKE ALL ON partners.{table.name} FROM PUBLIC, api, worker, restricted_admin"
        )
        op.execute(
            f"CREATE POLICY {table.name}_owner ON partners.{table.name} "
            "FOR ALL TO rise_owner USING (true) WITH CHECK (true)"
        )

    op.execute("""CREATE FUNCTION partners.set_availability(
      p_circle uuid,
      p_helper uuid,
      p_date date,
      p_avail boolean
    )
    RETURNS boolean
    LANGUAGE plpgsql
    SECURITY DEFINER
    SET search_path = pg_catalog, partners, circles
    AS $$
    BEGIN
      IF NOT EXISTS (
        SELECT 1 FROM circles.membership_periods mp
         WHERE mp.circle_id = p_circle AND mp.principal_id = p_helper AND mp.ended_at IS NULL
      ) THEN
        RETURN false;
      END IF;

      INSERT INTO partners.helper_availability(circle_id, helper_id, local_date, available, updated_at)
      VALUES (p_circle, p_helper, p_date, p_avail, clock_timestamp())
      ON CONFLICT (circle_id, helper_id, local_date) DO UPDATE
         SET available = EXCLUDED.available,
             updated_at = clock_timestamp();

      IF NOT p_avail THEN
        PERFORM partners.withdraw_helper_date(p_circle, p_helper, p_date);
      END IF;

      RETURN true;
    END;
    $$""")

    op.execute("""CREATE FUNCTION partners.withdraw_helper_date(
      p_circle uuid,
      p_helper uuid,
      p_date date
    )
    RETURNS integer
    LANGUAGE plpgsql
    SECURITY DEFINER
    SET search_path = pg_catalog, partners
    AS $$
    DECLARE
      v_doer uuid;
      v_count integer := 0;
    BEGIN
      FOR v_doer IN
        UPDATE partners.partner_assignments pa
           SET state = 'withdrawn', updated_at = clock_timestamp()
         WHERE pa.circle_id = p_circle
           AND pa.helper_id = p_helper
           AND pa.local_date = p_date
           AND pa.state = 'active'
         RETURNING pa.doer_id
      LOOP
        UPDATE partners.helper_day_load hdl
           SET assigned_count = GREATEST(0, hdl.assigned_count - 1),
               updated_at = clock_timestamp()
         WHERE hdl.helper_id = p_helper AND hdl.local_date = p_date;
        v_count := v_count + 1;
        PERFORM partners.assign_for_doer(p_circle, v_doer);
      END LOOP;
      RETURN v_count;
    END;
    $$""")

    op.execute("""CREATE FUNCTION partners.assign_for_doer(p_circle uuid, p_doer uuid)
    RETURNS uuid
    LANGUAGE plpgsql
    SECURITY DEFINER
    SET search_path = pg_catalog, partners, consent, circles, safety, goals
    AS $$
    DECLARE
      v_today date := goals.local_today(p_doer);
      v_existing uuid;
      v_cand record;
      v_now timestamptz := clock_timestamp();
    BEGIN
      SELECT pa.helper_id
        INTO v_existing
        FROM partners.partner_assignments pa
       WHERE pa.circle_id = p_circle
         AND pa.doer_id = p_doer
         AND pa.local_date = v_today
         AND pa.state = 'active'
         AND pa.expires_at > v_now;
      IF FOUND THEN
        RETURN v_existing;
      END IF;

      IF NOT EXISTS (
        SELECT 1 FROM circles.membership_periods mp
         WHERE mp.circle_id = p_circle AND mp.principal_id = p_doer AND mp.ended_at IS NULL
      ) THEN
        RETURN NULL;
      END IF;

      SELECT c.helper_id,
             c.id AS contract_id,
             c.current_version AS contract_version,
             COALESCE(hdl.assigned_count, 0) AS cur_load,
             COALESCE(
               (SELECT MAX(prev.created_at)
                  FROM partners.partner_assignments prev
                 WHERE prev.circle_id = p_circle
                   AND prev.doer_id = p_doer
                   AND prev.helper_id = c.helper_id),
               '1970-01-01T00:00:00Z'::timestamptz
             ) AS last_assigned
        INTO v_cand
        FROM consent.contracts c
        JOIN circles.membership_periods mh
          ON mh.circle_id = c.circle_id
         AND mh.principal_id = c.helper_id
         AND mh.ended_at IS NULL
        JOIN partners.helper_availability ha
          ON ha.circle_id = c.circle_id
         AND ha.helper_id = c.helper_id
         AND ha.local_date = v_today
         AND ha.available = true
        LEFT JOIN partners.helper_day_load hdl
          ON hdl.helper_id = c.helper_id
         AND hdl.local_date = v_today
       WHERE c.circle_id = p_circle
         AND c.doer_id = p_doer
         AND c.helper_id <> p_doer
         AND c.state = 'active'
         AND c.expires_at > v_now
         AND COALESCE(hdl.assigned_count, 0) < 2
         AND NOT safety.is_blocked(p_doer, c.helper_id)
       ORDER BY last_assigned ASC, cur_load ASC, c.helper_id ASC
       LIMIT 1;

      IF NOT FOUND THEN
        RETURN NULL;
      END IF;

      INSERT INTO partners.helper_day_load(helper_id, local_date, assigned_count, updated_at)
      VALUES (v_cand.helper_id, v_today, 1, v_now)
      ON CONFLICT (helper_id, local_date) DO UPDATE
         SET assigned_count = partners.helper_day_load.assigned_count + 1,
             updated_at = v_now;

      INSERT INTO partners.partner_assignments(
        id, circle_id, doer_id, helper_id, local_date,
        contract_id, contract_version, state, expires_at, created_at, updated_at
      ) VALUES (
        gen_random_uuid(), p_circle, p_doer, v_cand.helper_id, v_today,
        v_cand.contract_id, v_cand.contract_version, 'active',
        v_now + interval '24 hours', v_now, v_now
      );

      RETURN v_cand.helper_id;
    END;
    $$""")

    op.execute("""CREATE FUNCTION partners.list_for_actor(p_actor uuid)
    RETURNS TABLE(
      id uuid,
      circle_id uuid,
      doer_id uuid,
      helper_id uuid,
      local_date date,
      contract_id uuid,
      contract_version bigint,
      state text,
      expires_at timestamptz
    )
    LANGUAGE sql
    SECURITY DEFINER
    SET search_path = pg_catalog, partners
    AS $$
      SELECT pa.id, pa.circle_id, pa.doer_id, pa.helper_id, pa.local_date,
             pa.contract_id, pa.contract_version, pa.state, pa.expires_at
        FROM partners.partner_assignments pa
       WHERE (pa.doer_id = p_actor OR pa.helper_id = p_actor)
         AND pa.state = 'active'
         AND pa.expires_at > clock_timestamp()
       ORDER BY pa.local_date DESC, pa.id ASC;
    $$""")

    op.execute("""CREATE FUNCTION partners.withdraw_member(p_circle uuid, p_user uuid)
    RETURNS integer
    LANGUAGE plpgsql
    SECURITY DEFINER
    SET search_path = pg_catalog, partners
    AS $$
    DECLARE
      v_rec record;
      v_count integer := 0;
    BEGIN
      FOR v_rec IN
        UPDATE partners.partner_assignments pa
           SET state = 'withdrawn', updated_at = clock_timestamp()
         WHERE pa.circle_id = p_circle
           AND (pa.doer_id = p_user OR pa.helper_id = p_user)
           AND pa.state = 'active'
         RETURNING pa.helper_id, pa.local_date
      LOOP
        UPDATE partners.helper_day_load hdl
           SET assigned_count = GREATEST(0, hdl.assigned_count - 1),
               updated_at = clock_timestamp()
         WHERE hdl.helper_id = v_rec.helper_id AND hdl.local_date = v_rec.local_date;
        v_count := v_count + 1;
      END LOOP;
      RETURN v_count;
    END;
    $$""")

    op.execute("""CREATE FUNCTION partners.withdraw_circle(p_circle uuid)
    RETURNS integer
    LANGUAGE plpgsql
    SECURITY DEFINER
    SET search_path = pg_catalog, partners
    AS $$
    DECLARE
      v_rec record;
      v_count integer := 0;
    BEGIN
      FOR v_rec IN
        UPDATE partners.partner_assignments pa
           SET state = 'withdrawn', updated_at = clock_timestamp()
         WHERE pa.circle_id = p_circle
           AND pa.state = 'active'
         RETURNING pa.helper_id, pa.local_date
      LOOP
        UPDATE partners.helper_day_load hdl
           SET assigned_count = GREATEST(0, hdl.assigned_count - 1),
               updated_at = clock_timestamp()
         WHERE hdl.helper_id = v_rec.helper_id AND hdl.local_date = v_rec.local_date;
        v_count := v_count + 1;
      END LOOP;
      RETURN v_count;
    END;
    $$""")

    for fn in ("set_availability(uuid,uuid,date,boolean)", "list_for_actor(uuid)"):
        op.execute(f"REVOKE ALL ON FUNCTION partners.{fn} FROM PUBLIC")
        op.execute(f"GRANT EXECUTE ON FUNCTION partners.{fn} TO api")

    for fn in (
        "assign_for_doer(uuid,uuid)",
        "withdraw_helper_date(uuid,uuid,date)",
        "withdraw_member(uuid,uuid)",
        "withdraw_circle(uuid)",
    ):
        op.execute(f"REVOKE ALL ON FUNCTION partners.{fn} FROM PUBLIC")
        op.execute(f"GRANT EXECUTE ON FUNCTION partners.{fn} TO worker")


def downgrade() -> None:
    if os.getenv("APP_ENV") != "test":
        raise RuntimeError("disposable test database only")
    for fn in (
        "withdraw_circle(uuid)",
        "withdraw_member(uuid,uuid)",
        "list_for_actor(uuid)",
        "assign_for_doer(uuid,uuid)",
        "withdraw_helper_date(uuid,uuid,date)",
        "set_availability(uuid,uuid,date,boolean)",
    ):
        op.execute(f"DROP FUNCTION partners.{fn}")
    for name in ("helper_day_load", "partner_assignments", "helper_availability"):
        op.drop_table(name, schema="partners")
    op.execute("DROP SCHEMA partners")
