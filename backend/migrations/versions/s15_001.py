"""Profile civil-time schema: zone_periods, day_boundaries, week_zone_snapshots and routines."""

import os

import sqlalchemy as sa
from alembic import op

from app.core.db.runtime import metadata
from app.domains.identity.schema_v1 import tables as identity_tables
from app.domains.profile.schema_v1 import tables as profile_tables

revision = "s15_001"
down_revision = "s12_001"


def upgrade() -> None:
    op.execute("CREATE SCHEMA profile")
    op.execute("GRANT USAGE ON SCHEMA profile TO api, worker, restricted_admin, rise_purge")

    local_meta = sa.MetaData(naming_convention=metadata.naming_convention)
    identity_tables(local_meta)
    zone_periods, day_boundaries, week_snapshots = profile_tables(local_meta)
    bind = op.get_bind()
    for table in (zone_periods, day_boundaries, week_snapshots):
        table.create(bind)
        op.execute(f"ALTER TABLE profile.{table.name} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE profile.{table.name} FORCE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY {table.name}_owner ON profile.{table.name} "
            "TO rise_owner USING (true) WITH CHECK (true)"
        )
        op.execute(f"GRANT SELECT ON profile.{table.name} TO api")
        op.execute(
            f"CREATE POLICY {table.name}_actor_read ON profile.{table.name} FOR SELECT TO api "
            "USING (principal_id = nullif("
            "pg_catalog.current_setting('rise.actor', true), '')::uuid)"
        )

    op.execute("""
    CREATE FUNCTION profile.ensure_active_zone_period(
      p_principal uuid,
      p_period_id uuid,
      p_week_key text
    ) RETURNS TABLE(
      current_zone text,
      display_name text,
      version bigint,
      email text,
      created_at timestamptz,
      pending_zone text,
      pending_effective_at timestamptz
    )
    LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog AS $$
    #variable_conflict use_column
    DECLARE
      now_at timestamptz := infra.decision_time();
      p_state text;
      u_zone text;
      u_name text;
      u_ver bigint;
      u_email text;
      p_act timestamptz;
      p_created timestamptz;
      pend_zone text;
      pend_at timestamptz;
    BEGIN
      SELECT p.state, p.activated_at, p.created_at,
             u.zone, u.display_name, u.version, u.email_normalized
        INTO p_state, p_act, p_created, u_zone, u_name, u_ver, u_email
        FROM identity.principals p
        JOIN identity.users u ON u.principal_id = p.id
       WHERE p.id = p_principal
         FOR SHARE OF p;

      IF NOT FOUND OR p_state <> 'active' THEN
        RETURN;
      END IF;

      IF NOT EXISTS (
        SELECT 1 FROM profile.zone_periods zp WHERE zp.principal_id = p_principal
      ) THEN
        INSERT INTO profile.zone_periods(
          id, principal_id, zone, effective_from, effective_to,
          week_key, travel_gap_days, created_at
        ) VALUES (
          p_period_id, p_principal, u_zone, COALESCE(p_act, now_at), NULL, p_week_key, 0, now_at
        )
        ON CONFLICT (principal_id, effective_from) DO NOTHING;
      END IF;

      -- Active zone at now_at: latest period with effective_from <= now_at.
      SELECT zp.zone INTO u_zone
        FROM profile.zone_periods zp
       WHERE zp.principal_id = p_principal
         AND zp.effective_from <= now_at
       ORDER BY zp.effective_from DESC
       LIMIT 1;

      -- Pending scheduled change (at most one future period).
      SELECT zp.zone, zp.effective_from
        INTO pend_zone, pend_at
        FROM profile.zone_periods zp
       WHERE zp.principal_id = p_principal
         AND zp.effective_from > now_at
       ORDER BY zp.effective_from ASC
       LIMIT 1;

      RETURN QUERY SELECT u_zone, u_name, u_ver, u_email, p_created, pend_zone, pend_at;
    END;
    $$""")

    op.execute("""
    CREATE FUNCTION profile.max_credited_date(p_principal uuid)
    RETURNS date
    LANGUAGE sql SECURITY DEFINER SET search_path=pg_catalog AS $$
      SELECT max(local_date)
        FROM profile.day_boundaries
       WHERE principal_id = p_principal
         AND state IN ('processed', 'frozen')
    $$""")

    op.execute("""
    CREATE FUNCTION profile.update_profile(
      p_principal uuid,
      p_expected_version bigint,
      p_display_name text,
      p_new_zone text,
      p_effective_at timestamptz,
      p_curr_week_key text,
      p_next_week_key text,
      p_week_start timestamptz,
      p_week_end timestamptz,
      p_travel_gap smallint,
      p_new_period_id uuid,
      p_snapshot_id uuid
    ) RETURNS TABLE(
      outcome text,
      version bigint,
      current_zone text,
      display_name text,
      email text,
      effective_at timestamptz,
      pending_zone text,
      pending_effective_at timestamptz
    )
    LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog AS $$
    #variable_conflict use_column
    DECLARE
      now_at timestamptz := infra.decision_time();
      p_state text;
      u_ver bigint;
      u_zone text;
      u_name text;
      u_email text;
      cur_id uuid;
      cur_zone text;
      cur_from timestamptz;
      pend_exists boolean;
    BEGIN
      SELECT p.state, u.version, u.zone, u.display_name, u.email_normalized
        INTO p_state, u_ver, u_zone, u_name, u_email
        FROM identity.principals p
        JOIN identity.users u ON u.principal_id = p.id
       WHERE p.id = p_principal
         FOR UPDATE OF p, u;

      IF NOT FOUND OR p_state <> 'active' THEN
        RETURN QUERY SELECT 'denied'::text, 0::bigint, NULL::text, NULL::text, NULL::text,
                            NULL::timestamptz, NULL::text, NULL::timestamptz;
        RETURN;
      END IF;

      IF u_ver <> p_expected_version THEN
        RETURN QUERY SELECT 'conflict'::text, u_ver, u_zone, u_name, u_email,
                            NULL::timestamptz, NULL::text, NULL::timestamptz;
        RETURN;
      END IF;

      IF p_new_zone IS NOT NULL THEN
        SELECT EXISTS(
          SELECT 1 FROM profile.zone_periods zp
           WHERE zp.principal_id = p_principal AND zp.effective_from > now_at
        ) INTO pend_exists;

        IF pend_exists THEN
          RETURN QUERY SELECT 'pending_exists'::text, u_ver, u_zone, u_name, u_email,
                              NULL::timestamptz, NULL::text, NULL::timestamptz;
          RETURN;
        END IF;

        SELECT zp.id, zp.zone, zp.effective_from
          INTO cur_id, cur_zone, cur_from
          FROM profile.zone_periods zp
         WHERE zp.principal_id = p_principal AND zp.effective_to IS NULL
           FOR UPDATE;

        IF NOT FOUND OR p_effective_at IS NULL OR p_effective_at <= cur_from THEN
          RETURN QUERY SELECT 'conflict'::text, u_ver, u_zone, u_name, u_email,
                              NULL::timestamptz, NULL::text, NULL::timestamptz;
          RETURN;
        END IF;

        UPDATE profile.zone_periods
           SET effective_to = p_effective_at
         WHERE id = cur_id;

        INSERT INTO profile.zone_periods(
          id, principal_id, zone, effective_from, effective_to, week_key,
          travel_gap_days, created_at
        ) VALUES (
          p_new_period_id, p_principal, p_new_zone, p_effective_at, NULL,
          p_next_week_key, p_travel_gap, now_at
        );

        INSERT INTO profile.week_zone_snapshots(
          id, principal_id, week_key, zone, week_start_utc, week_end_utc, created_at
        ) VALUES (
          p_snapshot_id, p_principal, p_curr_week_key, cur_zone,
          p_week_start, p_week_end, now_at
        )
        ON CONFLICT (principal_id, week_key) DO NOTHING;
      END IF;

      IF p_display_name IS NOT NULL THEN
        u_name := p_display_name;
      END IF;

      IF p_display_name IS NOT NULL OR p_new_zone IS NOT NULL THEN
        UPDATE identity.users
           SET display_name = u_name,
               version = version + 1,
               updated_at = now_at
         WHERE principal_id = p_principal
         RETURNING version INTO u_ver;
      END IF;

      SELECT zp.zone INTO u_zone
        FROM profile.zone_periods zp
       WHERE zp.principal_id = p_principal AND zp.effective_from <= now_at
       ORDER BY zp.effective_from DESC
       LIMIT 1;

      RETURN QUERY SELECT
        'updated'::text,
        u_ver,
        COALESCE(u_zone, 'UTC'),
        u_name,
        u_email,
        COALESCE(p_effective_at, now_at),
        p_new_zone,
        p_effective_at;
    END;
    $$""")

    op.execute("""
    CREATE FUNCTION profile.upsert_day_boundary(
      p_id uuid,
      p_principal uuid,
      p_local_date date,
      p_zone text,
      p_start timestamptz,
      p_end timestamptz
    ) RETURNS boolean
    LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog AS $$
    DECLARE
      now_at timestamptz := infra.decision_time();
      inserted_id uuid;
    BEGIN
      INSERT INTO profile.day_boundaries(
        id, principal_id, local_date, zone, start_utc, end_utc, next_due_at,
        state, processed_at, created_at
      ) VALUES (
        p_id, p_principal, p_local_date, p_zone, p_start, p_end, p_end,
        'pending', NULL, now_at
      )
      ON CONFLICT (principal_id, local_date) DO NOTHING
      RETURNING id INTO inserted_id;
      RETURN inserted_id IS NOT NULL;
    END;
    $$""")

    op.execute("""
    CREATE FUNCTION profile.process_due_boundaries(p_limit integer)
    RETURNS integer
    LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog AS $$
    DECLARE
      now_at timestamptz := infra.decision_time();
      updated_count integer;
    BEGIN
      WITH due AS (
        SELECT id
          FROM profile.day_boundaries
         WHERE state = 'pending'
           AND next_due_at <= now_at
         ORDER BY next_due_at ASC
         LIMIT GREATEST(1, LEAST(p_limit, 500))
         FOR UPDATE SKIP LOCKED
      ),
      done AS (
        UPDATE profile.day_boundaries db
           SET state = 'processed',
               processed_at = now_at
          FROM due
         WHERE db.id = due.id
        RETURNING db.id
      )
      SELECT count(*)::integer INTO updated_count FROM done;
      RETURN updated_count;
    END;
    $$""")

    for fn in (
        "ensure_active_zone_period(uuid,uuid,text)",
        "max_credited_date(uuid)",
        "update_profile(uuid,bigint,text,text,timestamptz,text,text,timestamptz,timestamptz,smallint,uuid,uuid)",
        "upsert_day_boundary(uuid,uuid,date,text,timestamptz,timestamptz)",
    ):
        op.execute(f"REVOKE ALL ON FUNCTION profile.{fn} FROM PUBLIC")
        op.execute(f"GRANT EXECUTE ON FUNCTION profile.{fn} TO api")

    op.execute("REVOKE ALL ON FUNCTION profile.process_due_boundaries(integer) FROM PUBLIC")
    op.execute("GRANT EXECUTE ON FUNCTION profile.process_due_boundaries(integer) TO worker")
    op.execute(
        "REVOKE ALL ON FUNCTION profile.upsert_day_boundary("
        "uuid,uuid,date,text,timestamptz,timestamptz) FROM PUBLIC"
    )
    op.execute(
        "GRANT EXECUTE ON FUNCTION profile.upsert_day_boundary("
        "uuid,uuid,date,text,timestamptz,timestamptz) TO api, worker"
    )


def downgrade() -> None:
    if os.getenv("APP_ENV") != "test":
        raise RuntimeError("disposable test database only")
    for fn in (
        "process_due_boundaries(integer)",
        "upsert_day_boundary(uuid,uuid,date,text,timestamptz,timestamptz)",
        "update_profile(uuid,bigint,text,text,timestamptz,text,text,timestamptz,timestamptz,smallint,uuid,uuid)",
        "max_credited_date(uuid)",
        "ensure_active_zone_period(uuid,uuid,text)",
    ):
        op.execute(f"DROP FUNCTION profile.{fn}")
    for name in ("week_zone_snapshots", "day_boundaries", "zone_periods"):
        op.drop_table(name, schema="profile")
    op.execute("DROP SCHEMA profile")
