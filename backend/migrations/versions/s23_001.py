"""Devices schema: device_bindings, delivery_attempts, FORCE RLS, and push routines."""

import os

import sqlalchemy as sa
from alembic import op

from app.domains.devices.schema_v1 import tables as device_tables
from app.domains.identity.schema_v1 import tables as identity_tables
from app.domains.sessions.schema_v1 import tables as session_tables

revision = "s23_001"
down_revision = "s22_001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("CREATE SCHEMA devices")
    op.execute("REVOKE ALL ON SCHEMA devices FROM PUBLIC")
    op.execute("GRANT USAGE ON SCHEMA devices TO api, worker")

    meta = sa.MetaData()
    identity_tables(meta)
    session_tables(meta)
    created = device_tables(meta)
    for table in created:
        table.create(op.get_bind())

    for table in created:
        op.execute(f"ALTER TABLE devices.{table.name} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE devices.{table.name} FORCE ROW LEVEL SECURITY")
        op.execute(
            f"REVOKE ALL ON devices.{table.name} FROM PUBLIC, api, worker, restricted_admin"
        )
        op.execute(
            f"CREATE POLICY {table.name}_owner ON devices.{table.name} "
            "FOR ALL TO rise_owner USING (true) WITH CHECK (true)"
        )

    op.execute("""CREATE FUNCTION devices.upsert_binding(
      p_id uuid,
      p_principal uuid,
      p_session uuid,
      p_inst text,
      p_platform text,
      p_fp bytea,
      p_enc bytea
    )
    RETURNS TABLE(accepted boolean, binding_generation bigint, updated_at timestamptz)
    LANGUAGE plpgsql
    SECURITY DEFINER
    SET search_path = pg_catalog, devices, sessions, identity
    AS $$
    DECLARE
      v_gen bigint;
      v_upd timestamptz;
    BEGIN
      IF NOT EXISTS (
        SELECT 1
          FROM sessions.sessions s
          JOIN identity.principals p ON p.id = s.principal_id
         WHERE s.id = p_session
           AND s.principal_id = p_principal
           AND s.revoked_at IS NULL
           AND s.expires_at > clock_timestamp()
           AND p.state = 'active'
      ) THEN
        RETURN QUERY SELECT false, 0::bigint, clock_timestamp();
        RETURN;
      END IF;

      DELETE FROM devices.device_bindings db
       WHERE db.token_fingerprint = p_fp
         AND db.installation_id <> p_inst;

      INSERT INTO devices.device_bindings(
        id, principal_id, session_id, installation_id, platform,
        token_fingerprint, encrypted_token, binding_generation,
        created_at, updated_at, invalidated_at
      ) VALUES (
        p_id, p_principal, p_session, p_inst, p_platform,
        p_fp, p_enc, 1,
        clock_timestamp(), clock_timestamp(), NULL
      )
      ON CONFLICT (installation_id) DO UPDATE
         SET principal_id = EXCLUDED.principal_id,
             session_id = EXCLUDED.session_id,
             platform = EXCLUDED.platform,
             token_fingerprint = EXCLUDED.token_fingerprint,
             encrypted_token = EXCLUDED.encrypted_token,
             binding_generation = devices.device_bindings.binding_generation + 1,
             updated_at = clock_timestamp(),
             invalidated_at = NULL
      RETURNING devices.device_bindings.binding_generation,
                devices.device_bindings.updated_at
        INTO v_gen, v_upd;

      RETURN QUERY SELECT true, v_gen, v_upd;
    END;
    $$""")

    op.execute("""CREATE FUNCTION devices.unbind_installation(p_principal uuid, p_inst text)
    RETURNS boolean
    LANGUAGE plpgsql
    SECURITY DEFINER
    SET search_path = pg_catalog, devices
    AS $$
    BEGIN
      DELETE FROM devices.device_bindings db
       WHERE db.principal_id = p_principal
         AND db.installation_id = p_inst;
      RETURN FOUND;
    END;
    $$""")

    op.execute("""CREATE FUNCTION devices.unbind_session(p_session uuid)
    RETURNS integer
    LANGUAGE plpgsql
    SECURITY DEFINER
    SET search_path = pg_catalog, devices
    AS $$
    DECLARE
      v_count integer;
    BEGIN
      DELETE FROM devices.device_bindings db
       WHERE db.session_id = p_session;
      GET DIAGNOSTICS v_count = ROW_COUNT;
      RETURN v_count;
    END;
    $$""")

    op.execute("""CREATE FUNCTION devices.push_policy_for(p_user uuid, p_cat text)
    RETURNS TABLE(push_enabled boolean, quiet_hours_enabled boolean, zone text)
    LANGUAGE sql
    SECURITY DEFINER
    SET search_path = pg_catalog, identity, notifications, profile
    AS $$
      SELECT COALESCE(np.push_enabled, false),
             COALESCE(np.quiet_hours_enabled, true),
             COALESCE(zp.zone, 'UTC')
        FROM identity.principals p
        LEFT JOIN notifications.notification_prefs np
          ON np.principal_id = p.id AND np.category = p_cat
        LEFT JOIN profile.zone_periods zp
          ON zp.principal_id = p.id AND zp.effective_to IS NULL
       WHERE p.id = p_user
         AND p.state = 'active';
    $$""")

    op.execute("""CREATE FUNCTION devices.enqueue_attempts(
      p_event uuid,
      p_user uuid,
      p_cat text,
      p_expires timestamptz
    )
    RETURNS integer
    LANGUAGE plpgsql
    SECURITY DEFINER
    SET search_path = pg_catalog, devices, sessions
    AS $$
    DECLARE
      v_count integer;
    BEGIN
      INSERT INTO devices.delivery_attempts(
        id, event_id, installation_id, principal_id, category,
        status, attempt_count, last_error, next_attempt_at,
        expires_at, created_at, updated_at
      )
      SELECT gen_random_uuid(), p_event, db.installation_id, db.principal_id, p_cat,
             'pending', 0, NULL, NULL,
             p_expires, clock_timestamp(), clock_timestamp()
        FROM devices.device_bindings db
        JOIN sessions.sessions s ON s.id = db.session_id
       WHERE db.principal_id = p_user
         AND db.invalidated_at IS NULL
         AND s.revoked_at IS NULL
         AND s.expires_at > clock_timestamp()
      ON CONFLICT (event_id, installation_id) DO NOTHING;
      GET DIAGNOSTICS v_count = ROW_COUNT;
      RETURN v_count;
    END;
    $$""")

    op.execute("""CREATE FUNCTION devices.record_suppressed_attempts(
      p_event uuid,
      p_user uuid,
      p_cat text,
      p_expires timestamptz
    )
    RETURNS integer
    LANGUAGE plpgsql
    SECURITY DEFINER
    SET search_path = pg_catalog, devices, sessions
    AS $$
    DECLARE
      v_count integer;
    BEGIN
      INSERT INTO devices.delivery_attempts(
        id, event_id, installation_id, principal_id, category,
        status, attempt_count, last_error, next_attempt_at,
        expires_at, created_at, updated_at
      )
      SELECT gen_random_uuid(), p_event, db.installation_id, db.principal_id, p_cat,
             'suppressed', 0, 'QUIET_HOURS', NULL,
             p_expires, clock_timestamp(), clock_timestamp()
        FROM devices.device_bindings db
        JOIN sessions.sessions s ON s.id = db.session_id
       WHERE db.principal_id = p_user
         AND db.invalidated_at IS NULL
         AND s.revoked_at IS NULL
         AND s.expires_at > clock_timestamp()
      ON CONFLICT (event_id, installation_id) DO NOTHING;
      GET DIAGNOSTICS v_count = ROW_COUNT;
      RETURN v_count;
    END;
    $$""")

    op.execute("""CREATE FUNCTION devices.claim_pending_attempts(p_event uuid)
    RETURNS TABLE(
      attempt_id uuid,
      installation_id text,
      principal_id uuid,
      category text,
      encrypted_token bytea,
      attempt_count integer,
      expires_at timestamptz,
      push_enabled boolean,
      quiet_hours_enabled boolean,
      zone text
    )
    LANGUAGE sql
    SECURITY DEFINER
    SET search_path = pg_catalog, devices, sessions, identity, notifications, profile
    AS $$
      SELECT da.id,
             da.installation_id,
             da.principal_id,
             da.category,
             db.encrypted_token,
             da.attempt_count,
             da.expires_at,
             COALESCE(np.push_enabled, false),
             COALESCE(np.quiet_hours_enabled, true),
             COALESCE(zp.zone, 'UTC')
        FROM devices.delivery_attempts da
        JOIN devices.device_bindings db
          ON db.installation_id = da.installation_id
         AND db.principal_id = da.principal_id
        JOIN sessions.sessions s ON s.id = db.session_id
        JOIN identity.principals p ON p.id = da.principal_id
        LEFT JOIN notifications.notification_prefs np
          ON np.principal_id = da.principal_id AND np.category = da.category
        LEFT JOIN profile.zone_periods zp
          ON zp.principal_id = da.principal_id AND zp.effective_to IS NULL
       WHERE da.event_id = p_event
         AND da.status IN ('pending', 'failed_transient')
         AND db.invalidated_at IS NULL
         AND s.revoked_at IS NULL
         AND s.expires_at > clock_timestamp()
         AND p.state = 'active'
         AND (da.next_attempt_at IS NULL OR da.next_attempt_at <= clock_timestamp());
    $$""")

    op.execute("""CREATE FUNCTION devices.update_attempt_status(
      p_id uuid,
      p_status text,
      p_err text,
      p_next timestamptz
    )
    RETURNS void
    LANGUAGE plpgsql
    SECURITY DEFINER
    SET search_path = pg_catalog, devices
    AS $$
    BEGIN
      UPDATE devices.delivery_attempts da
         SET status = p_status,
             attempt_count = da.attempt_count + 1,
             last_error = p_err,
             next_attempt_at = p_next,
             updated_at = clock_timestamp()
       WHERE da.id = p_id;
    END;
    $$""")

    op.execute("""CREATE FUNCTION devices.invalidate_installation(p_inst text)
    RETURNS void
    LANGUAGE plpgsql
    SECURITY DEFINER
    SET search_path = pg_catalog, devices
    AS $$
    BEGIN
      UPDATE devices.device_bindings db
         SET invalidated_at = clock_timestamp(),
             updated_at = clock_timestamp()
       WHERE db.installation_id = p_inst
         AND db.invalidated_at IS NULL;
    END;
    $$""")

    for fn in (
        "upsert_binding(uuid,uuid,uuid,text,text,bytea,bytea)",
        "unbind_installation(uuid,text)",
    ):
        op.execute(f"REVOKE ALL ON FUNCTION devices.{fn} FROM PUBLIC")
        op.execute(f"GRANT EXECUTE ON FUNCTION devices.{fn} TO api")

    op.execute("REVOKE ALL ON FUNCTION devices.unbind_session(uuid) FROM PUBLIC")
    op.execute("GRANT EXECUTE ON FUNCTION devices.unbind_session(uuid) TO api, worker")

    for fn in (
        "push_policy_for(uuid,text)",
        "enqueue_attempts(uuid,uuid,text,timestamptz)",
        "record_suppressed_attempts(uuid,uuid,text,timestamptz)",
        "claim_pending_attempts(uuid)",
        "update_attempt_status(uuid,text,text,timestamptz)",
        "invalidate_installation(text)",
    ):
        op.execute(f"REVOKE ALL ON FUNCTION devices.{fn} FROM PUBLIC")
        op.execute(f"GRANT EXECUTE ON FUNCTION devices.{fn} TO worker")


def downgrade() -> None:
    if os.getenv("APP_ENV") != "test":
        raise RuntimeError("disposable test database only")
    for fn in (
        "invalidate_installation(text)",
        "update_attempt_status(uuid,text,text,timestamptz)",
        "claim_pending_attempts(uuid)",
        "record_suppressed_attempts(uuid,uuid,text,timestamptz)",
        "enqueue_attempts(uuid,uuid,text,timestamptz)",
        "push_policy_for(uuid,text)",
        "unbind_session(uuid)",
        "unbind_installation(uuid,text)",
        "upsert_binding(uuid,uuid,uuid,text,text,bytea,bytea)",
    ):
        op.execute(f"DROP FUNCTION devices.{fn}")
    for name in ("delivery_attempts", "device_bindings"):
        op.drop_table(name, schema="devices")
    op.execute("DROP SCHEMA devices")
