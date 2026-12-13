"""Workforce admin principals, sessions, role bindings, assignments, and append-only audits."""

import os

import sqlalchemy as sa
from alembic import op

from app.admin.schema_v1 import tables as admin_tables

revision = "s16_001"
down_revision = "s15_001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("CREATE SCHEMA admin")
    op.execute("REVOKE ALL ON SCHEMA admin FROM PUBLIC")
    op.execute("GRANT USAGE ON SCHEMA admin TO restricted_admin")

    meta = sa.MetaData()
    created = admin_tables(meta)
    meta.create_all(op.get_bind())

    for table in created:
        op.execute(f"ALTER TABLE admin.{table.name} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE admin.{table.name} FORCE ROW LEVEL SECURITY")
        op.execute(f"REVOKE ALL ON admin.{table.name} FROM PUBLIC, api, worker")
        op.execute(
            f"CREATE POLICY {table.name}_owner ON admin.{table.name} "
            "FOR ALL TO rise_owner USING (true) WITH CHECK (true)"
        )

    op.execute("REVOKE UPDATE, DELETE, TRUNCATE ON admin.case_access_audits FROM restricted_admin")

    op.execute("""CREATE FUNCTION admin.prevent_audit_mutation()
    RETURNS trigger
    LANGUAGE plpgsql
    AS $$
    BEGIN
      RAISE EXCEPTION 'admin.case_access_audits is append-only';
    END;
    $$""")

    op.execute("""CREATE TRIGGER trg_case_access_audits_append_only
    BEFORE UPDATE OR DELETE ON admin.case_access_audits
    FOR EACH ROW EXECUTE FUNCTION admin.prevent_audit_mutation()""")

    op.execute("""CREATE FUNCTION admin.create_oidc_state(
      p_state_digest bytea,
      p_nonce text,
      p_code_verifier text,
      p_ttl_seconds integer
    )
    RETURNS void
    LANGUAGE plpgsql
    SECURITY DEFINER
    SET search_path = pg_catalog, admin
    AS $$
    DECLARE
      now_at timestamptz := clock_timestamp();
    BEGIN
      INSERT INTO admin.oidc_auth_states(
        state_digest, nonce, code_verifier, expires_at, consumed_at
      ) VALUES (
        p_state_digest,
        p_nonce,
        p_code_verifier,
        now_at + make_interval(secs => p_ttl_seconds),
        NULL
      );
    END;
    $$""")

    op.execute("""CREATE FUNCTION admin.consume_oidc_state(p_state_digest bytea)
    RETURNS TABLE(nonce text, code_verifier text)
    LANGUAGE plpgsql
    SECURITY DEFINER
    SET search_path = pg_catalog, admin
    AS $$
    DECLARE
      now_at timestamptz := clock_timestamp();
    BEGIN
      RETURN QUERY
      UPDATE admin.oidc_auth_states s
         SET consumed_at = now_at
       WHERE s.state_digest = p_state_digest
         AND s.consumed_at IS NULL
         AND s.expires_at > now_at
      RETURNING s.nonce, s.code_verifier;
    END;
    $$""")

    op.execute("""CREATE FUNCTION admin.open_admin_session(
      p_issuer text,
      p_sub text,
      p_session_digest bytea,
      p_csrf_token text,
      p_amr_mfa boolean,
      p_session_id uuid,
      p_audit_id uuid
    )
    RETURNS TABLE(session_id uuid, admin_principal_id uuid, roles text[])
    LANGUAGE plpgsql
    SECURITY DEFINER
    SET search_path = pg_catalog, admin
    AS $$
    DECLARE
      now_at timestamptz := clock_timestamp();
      p_id uuid;
      p_roles text[];
    BEGIN
      IF NOT p_amr_mfa THEN
        RETURN;
      END IF;
      SELECT ap.id INTO p_id
        FROM admin.admin_principals ap
       WHERE ap.oidc_issuer = p_issuer
         AND ap.oidc_sub = p_sub
         AND ap.active = true;
      IF NOT FOUND THEN
        RETURN;
      END IF;
      SELECT array_agg(rb.role ORDER BY rb.role) INTO p_roles
        FROM admin.role_bindings rb
       WHERE rb.admin_principal_id = p_id
         AND rb.active = true;
      IF p_roles IS NULL OR cardinality(p_roles) = 0 THEN
        RETURN;
      END IF;
      INSERT INTO admin.admin_sessions(
        id, admin_principal_id, session_token_digest, csrf_token, amr_mfa,
        created_at, last_seen_at, idle_expires_at, absolute_expires_at, revoked_at
      ) VALUES (
        p_session_id,
        p_id,
        p_session_digest,
        p_csrf_token,
        true,
        now_at,
        now_at,
        now_at + interval '15 minutes',
        now_at + interval '8 hours',
        NULL
      );
      INSERT INTO admin.case_access_audits(
        id, admin_principal_id, session_id, action, case_ref, outcome, reason, occurred_at
      ) VALUES (
        p_audit_id, p_id, p_session_id, 'admin.login', NULL, 'allowed', 'oidc_mfa', now_at
      );
      RETURN QUERY SELECT p_session_id, p_id, p_roles;
    END;
    $$""")

    op.execute("""CREATE FUNCTION admin.verify_admin_session(p_session_digest bytea)
    RETURNS TABLE(
      session_id uuid,
      admin_principal_id uuid,
      csrf_token text,
      display_name text,
      roles text[]
    )
    LANGUAGE plpgsql
    SECURITY DEFINER
    SET search_path = pg_catalog, admin
    AS $$
    DECLARE
      now_at timestamptz := clock_timestamp();
      s_id uuid;
      p_id uuid;
      s_csrf text;
      p_name text;
      s_abs timestamptz;
      p_roles text[];
    BEGIN
      SELECT s.id, s.admin_principal_id, s.csrf_token, ap.display_name, s.absolute_expires_at
        INTO s_id, p_id, s_csrf, p_name, s_abs
        FROM admin.admin_sessions s
        JOIN admin.admin_principals ap ON ap.id = s.admin_principal_id
       WHERE s.session_token_digest = p_session_digest
         AND s.revoked_at IS NULL
         AND s.amr_mfa = true
         AND s.idle_expires_at > now_at
         AND s.absolute_expires_at > now_at
         AND ap.active = true
         FOR UPDATE OF s;
      IF NOT FOUND THEN
        RETURN;
      END IF;
      SELECT array_agg(rb.role ORDER BY rb.role) INTO p_roles
        FROM admin.role_bindings rb
       WHERE rb.admin_principal_id = p_id
         AND rb.active = true;
      IF p_roles IS NULL OR cardinality(p_roles) = 0 THEN
        RETURN;
      END IF;
      UPDATE admin.admin_sessions
         SET last_seen_at = now_at,
             idle_expires_at = LEAST(s_abs, now_at + interval '15 minutes')
       WHERE id = s_id;
      RETURN QUERY SELECT s_id, p_id, s_csrf, p_name, p_roles;
    END;
    $$""")

    op.execute("""CREATE FUNCTION admin.revoke_admin_session(
      p_session_digest bytea,
      p_audit_id uuid
    )
    RETURNS boolean
    LANGUAGE plpgsql
    SECURITY DEFINER
    SET search_path = pg_catalog, admin
    AS $$
    DECLARE
      now_at timestamptz := clock_timestamp();
      s_id uuid;
      p_id uuid;
    BEGIN
      UPDATE admin.admin_sessions s
         SET revoked_at = now_at
       WHERE s.session_token_digest = p_session_digest
         AND s.revoked_at IS NULL
      RETURNING s.id, s.admin_principal_id INTO s_id, p_id;
      IF NOT FOUND THEN
        RETURN false;
      END IF;
      INSERT INTO admin.case_access_audits(
        id, admin_principal_id, session_id, action, case_ref, outcome, reason, occurred_at
      ) VALUES (
        p_audit_id, p_id, s_id, 'admin.logout', NULL, 'allowed', 'user_logout', now_at
      );
      RETURN true;
    END;
    $$""")

    op.execute("""CREATE FUNCTION admin.list_assigned_cases(p_admin_id uuid)
    RETURNS TABLE(
      case_ref uuid,
      case_kind text,
      status text,
      assigned_at timestamptz
    )
    LANGUAGE sql
    SECURITY DEFINER
    SET search_path = pg_catalog, admin
    AS $$
      SELECT ca.case_ref, ca.case_kind, ca.status, ca.assigned_at
        FROM admin.case_assignments ca
       WHERE ca.assigned_admin_id = p_admin_id
       ORDER BY ca.assigned_at DESC, ca.case_ref ASC;
    $$""")

    op.execute("""CREATE FUNCTION admin.authorize_case_access(
      p_admin_id uuid,
      p_session_id uuid,
      p_case_ref uuid,
      p_action text
    )
    RETURNS TABLE(allowed boolean, case_kind text, status text)
    LANGUAGE plpgsql
    SECURITY DEFINER
    SET search_path = pg_catalog, admin
    AS $$
    DECLARE
      now_at timestamptz := clock_timestamp();
      c_kind text;
      c_status text;
    BEGIN
      SELECT ca.case_kind, ca.status
        INTO c_kind, c_status
        FROM admin.case_assignments ca
       WHERE ca.case_ref = p_case_ref
         AND ca.assigned_admin_id = p_admin_id;
      IF NOT FOUND THEN
        INSERT INTO admin.case_access_audits(
          id, admin_principal_id, session_id, action, case_ref, outcome, reason, occurred_at
        ) VALUES (
          gen_random_uuid(), p_admin_id, p_session_id, p_action,
          p_case_ref, 'denied', 'not_assigned', now_at
        );
        RETURN QUERY SELECT false, NULL::text, NULL::text;
        RETURN;
      END IF;
      INSERT INTO admin.case_access_audits(
        id, admin_principal_id, session_id, action, case_ref, outcome, reason, occurred_at
      ) VALUES (
        gen_random_uuid(), p_admin_id, p_session_id, p_action,
        p_case_ref, 'allowed', 'assigned', now_at
      );
      RETURN QUERY SELECT true, c_kind, c_status;
    END;
    $$""")

    op.execute("""CREATE FUNCTION admin.record_case_audit(
      p_admin_id uuid,
      p_session_id uuid,
      p_action text,
      p_case_ref uuid,
      p_outcome text,
      p_reason text
    )
    RETURNS uuid
    LANGUAGE plpgsql
    SECURITY DEFINER
    SET search_path = pg_catalog, admin
    AS $$
    DECLARE
      new_id uuid := gen_random_uuid();
    BEGIN
      INSERT INTO admin.case_access_audits(
        id, admin_principal_id, session_id, action, case_ref, outcome, reason, occurred_at
      ) VALUES (
        new_id, p_admin_id, p_session_id, p_action, p_case_ref,
        p_outcome, p_reason, clock_timestamp()
      );
      RETURN new_id;
    END;
    $$""")

    for fn in (
        "create_oidc_state(bytea,text,text,integer)",
        "consume_oidc_state(bytea)",
        "open_admin_session(text,text,bytea,text,boolean,uuid,uuid)",
        "verify_admin_session(bytea)",
        "revoke_admin_session(bytea,uuid)",
        "list_assigned_cases(uuid)",
        "authorize_case_access(uuid,uuid,uuid,text)",
        "record_case_audit(uuid,uuid,text,uuid,text,text)",
    ):
        op.execute(f"REVOKE ALL ON FUNCTION admin.{fn} FROM PUBLIC")
        op.execute(f"GRANT EXECUTE ON FUNCTION admin.{fn} TO restricted_admin")


def downgrade() -> None:
    if os.getenv("APP_ENV") != "test":
        raise RuntimeError("disposable test database only")
    for fn in (
        "record_case_audit(uuid,uuid,text,uuid,text,text)",
        "authorize_case_access(uuid,uuid,uuid,text)",
        "list_assigned_cases(uuid)",
        "revoke_admin_session(bytea,uuid)",
        "verify_admin_session(bytea)",
        "open_admin_session(text,text,bytea,text,boolean,uuid,uuid)",
        "consume_oidc_state(bytea)",
        "create_oidc_state(bytea,text,text,integer)",
    ):
        op.execute(f"DROP FUNCTION admin.{fn}")
    op.execute("DROP TRIGGER trg_case_access_audits_append_only ON admin.case_access_audits")
    op.execute("DROP FUNCTION admin.prevent_audit_mutation()")
    for name in (
        "case_access_audits",
        "case_assignments",
        "oidc_auth_states",
        "admin_sessions",
        "role_bindings",
        "admin_principals",
    ):
        op.drop_table(name, schema="admin")
    op.execute("DROP SCHEMA admin")
