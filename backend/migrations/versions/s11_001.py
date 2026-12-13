"""Sessions, refresh token families, login failure throttling, and live session routines."""

import os

import sqlalchemy as sa
from alembic import op

from app.core.db.runtime import metadata
from app.domains.identity.schema_v1 import tables as identity_tables
from app.domains.sessions.schema_v1 import tables

revision = "s11_001"
down_revision = "s10_001"


def upgrade() -> None:
    op.execute("CREATE SCHEMA sessions")
    op.execute("GRANT USAGE ON SCHEMA sessions TO api, worker, restricted_admin, rise_purge")
    local_meta = sa.MetaData(naming_convention=metadata.naming_convention)
    identity_tables(local_meta)
    sessions, refresh_tokens, login_failures = tables(local_meta)
    bind = op.get_bind()
    for table in (sessions, refresh_tokens, login_failures):
        table.create(bind)
        op.execute(f"ALTER TABLE sessions.{table.name} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE sessions.{table.name} FORCE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY {table.name}_owner ON sessions.{table.name} "
            "TO rise_owner USING (true) WITH CHECK (true)"
        )

    op.execute("GRANT SELECT ON sessions.sessions TO api")
    op.execute(
        "CREATE POLICY sessions_actor_read ON sessions.sessions FOR SELECT TO api "
        "USING (principal_id = nullif(pg_catalog.current_setting('rise.actor', true), '')::uuid)"
    )

    op.execute("""
    CREATE FUNCTION sessions.login_lookup(p_email text)
    RETURNS TABLE(
      principal_id uuid,
      state text,
      password_hash text,
      locked_until timestamptz
    )
    LANGUAGE sql SECURITY DEFINER SET search_path=pg_catalog AS $$
      SELECT p.id,
             p.state,
             u.password_hash,
             CASE
               WHEN lf.locked_until IS NOT NULL AND lf.locked_until > infra.decision_time()
               THEN lf.locked_until
               ELSE NULL
             END
        FROM identity.users u
        JOIN identity.principals p ON p.id = u.principal_id
        LEFT JOIN sessions.login_failures lf ON lf.principal_id = p.id
       WHERE u.email_normalized = p_email
    $$""")

    op.execute("""
    CREATE FUNCTION sessions.record_login_failure(p_principal uuid)
    RETURNS timestamptz
    LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog AS $$
    DECLARE
      now_at timestamptz := infra.decision_time();
      row_attempts smallint;
      row_window timestamptz;
      row_locked timestamptz;
    BEGIN
      IF p_principal IS NULL THEN
        RAISE EXCEPTION 'invalid principal' USING ERRCODE='22023';
      END IF;

      SELECT attempts, window_started_at, locked_until
        INTO row_attempts, row_window, row_locked
        FROM sessions.login_failures
       WHERE principal_id = p_principal
         FOR UPDATE;

      IF NOT FOUND THEN
        INSERT INTO sessions.login_failures(principal_id, attempts, window_started_at, locked_until)
          VALUES (p_principal, 1, now_at, NULL);
        RETURN NULL;
      END IF;

      IF row_locked IS NOT NULL AND row_locked > now_at THEN
        RETURN row_locked;
      END IF;

      IF row_window + interval '15 minutes' <= now_at THEN
        UPDATE sessions.login_failures
           SET attempts = 1, window_started_at = now_at, locked_until = NULL
         WHERE principal_id = p_principal;
        RETURN NULL;
      END IF;

      row_attempts := LEAST(row_attempts + 1, 5);
      IF row_attempts >= 5 THEN
        row_locked := now_at + interval '15 minutes';
      ELSE
        row_locked := NULL;
      END IF;

      UPDATE sessions.login_failures
         SET attempts = row_attempts, locked_until = row_locked
       WHERE principal_id = p_principal;
      RETURN row_locked;
    END;
    $$""")

    op.execute("""
    CREATE FUNCTION sessions.issue_session(
      p_principal uuid,
      p_session_id uuid,
      p_family_id uuid,
      p_token_id uuid,
      p_token_digest bytea,
      p_device_id text
    ) RETURNS TABLE(session_id uuid, family_id uuid, expires_at timestamptz)
    LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog AS $$
    DECLARE
      now_at timestamptz := infra.decision_time();
      p_state text;
      family_exp timestamptz := now_at + interval '30 days';
    BEGIN
      IF p_principal IS NULL OR p_session_id IS NULL OR p_family_id IS NULL
         OR p_token_id IS NULL OR p_token_digest IS NULL
         OR octet_length(p_token_digest) <> 32 THEN
        RAISE EXCEPTION 'invalid session input' USING ERRCODE='22023';
      END IF;

      SELECT state INTO p_state
        FROM identity.principals
       WHERE id = p_principal
         FOR SHARE;

      IF NOT FOUND OR p_state <> 'active' THEN
        RAISE EXCEPTION 'principal not active' USING ERRCODE='22023';
      END IF;

      DELETE FROM sessions.login_failures WHERE principal_id = p_principal;

      INSERT INTO sessions.sessions(
        id, principal_id, family_id, device_id, created_at, expires_at,
        revoked_at, revoked_reason, last_seen_at
      ) VALUES (
        p_session_id, p_principal, p_family_id, p_device_id, now_at, family_exp,
        NULL, NULL, now_at
      );

      INSERT INTO sessions.refresh_tokens(
        id, session_id, principal_id, family_id, token_digest, generation,
        replaced_by, created_at, expires_at, used_at, revoked_at
      ) VALUES (
        p_token_id, p_session_id, p_principal, p_family_id, p_token_digest, 1,
        NULL, now_at, family_exp, NULL, NULL
      );

      RETURN QUERY SELECT p_session_id, p_family_id, family_exp;
    END;
    $$""")

    op.execute("""
    CREATE FUNCTION sessions.rotate_refresh(
      p_token_digest bytea,
      p_new_token_id uuid,
      p_new_digest bytea
    ) RETURNS TABLE(
      outcome text,
      principal_id uuid,
      session_id uuid,
      family_id uuid,
      expires_at timestamptz,
      generation bigint
    )
    LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog AS $$
    #variable_conflict use_column
    DECLARE
      now_at timestamptz := infra.decision_time();
      rt record;
      sess record;
      p_state text;
    BEGIN
      IF p_token_digest IS NULL OR octet_length(p_token_digest) <> 32
         OR p_new_token_id IS NULL OR p_new_digest IS NULL
         OR octet_length(p_new_digest) <> 32 THEN
        RAISE EXCEPTION 'invalid refresh input' USING ERRCODE='22023';
      END IF;

      SELECT id, session_id, principal_id, family_id, generation, expires_at, used_at, revoked_at
        INTO rt
        FROM sessions.refresh_tokens
       WHERE token_digest = p_token_digest
         FOR UPDATE;

      IF NOT FOUND THEN
        RETURN QUERY SELECT 'invalid'::text, NULL::uuid, NULL::uuid, NULL::uuid,
                            NULL::timestamptz, 0::bigint;
        RETURN;
      END IF;

      SELECT id, revoked_at, expires_at
        INTO sess
        FROM sessions.sessions
       WHERE id = rt.session_id
         FOR UPDATE;

      SELECT state INTO p_state
        FROM identity.principals
       WHERE id = rt.principal_id
         FOR SHARE;

      IF p_state IS NULL OR p_state <> 'active' THEN
        UPDATE sessions.sessions
           SET revoked_at = COALESCE(revoked_at, now_at),
               revoked_reason = COALESCE(revoked_reason, 'account_terminated')
         WHERE id = rt.session_id;
        UPDATE sessions.refresh_tokens
           SET revoked_at = COALESCE(revoked_at, now_at)
         WHERE family_id = rt.family_id AND revoked_at IS NULL;
        RETURN QUERY SELECT 'revoked'::text, rt.principal_id, rt.session_id, rt.family_id,
                            NULL::timestamptz, 0::bigint;
        RETURN;
      END IF;

      IF sess.revoked_at IS NOT NULL THEN
        UPDATE sessions.refresh_tokens
           SET revoked_at = COALESCE(revoked_at, now_at)
         WHERE family_id = rt.family_id AND revoked_at IS NULL;
        RETURN QUERY SELECT 'revoked'::text, rt.principal_id, rt.session_id, rt.family_id,
                            NULL::timestamptz, 0::bigint;
        RETURN;
      END IF;

      IF rt.used_at IS NOT NULL OR rt.revoked_at IS NOT NULL THEN
        UPDATE sessions.sessions
           SET revoked_at = now_at,
               revoked_reason = 'reuse_detected'
         WHERE id = rt.session_id AND revoked_at IS NULL;
        UPDATE sessions.refresh_tokens
           SET revoked_at = COALESCE(revoked_at, now_at)
         WHERE family_id = rt.family_id AND revoked_at IS NULL;
        RETURN QUERY SELECT 'reuse'::text, rt.principal_id, rt.session_id, rt.family_id,
                            NULL::timestamptz, 0::bigint;
        RETURN;
      END IF;

      IF rt.expires_at <= now_at OR sess.expires_at <= now_at THEN
        UPDATE sessions.sessions
           SET revoked_at = COALESCE(revoked_at, now_at),
               revoked_reason = COALESCE(revoked_reason, 'expired')
         WHERE id = rt.session_id;
        UPDATE sessions.refresh_tokens
           SET revoked_at = COALESCE(revoked_at, now_at)
         WHERE family_id = rt.family_id AND revoked_at IS NULL;
        RETURN QUERY SELECT 'expired'::text, rt.principal_id, rt.session_id, rt.family_id,
                            NULL::timestamptz, 0::bigint;
        RETURN;
      END IF;

      UPDATE sessions.refresh_tokens
         SET used_at = now_at
       WHERE id = rt.id;

      INSERT INTO sessions.refresh_tokens(
        id, session_id, principal_id, family_id, token_digest, generation,
        replaced_by, created_at, expires_at, used_at, revoked_at
      ) VALUES (
        p_new_token_id, rt.session_id, rt.principal_id, rt.family_id, p_new_digest,
        rt.generation + 1, NULL, now_at, sess.expires_at, NULL, NULL
      );

      UPDATE sessions.refresh_tokens
         SET replaced_by = p_new_token_id
       WHERE id = rt.id;

      UPDATE sessions.sessions
         SET last_seen_at = now_at
       WHERE id = rt.session_id;

      RETURN QUERY SELECT 'rotated'::text, rt.principal_id, rt.session_id, rt.family_id,
                          sess.expires_at, rt.generation + 1;
    END;
    $$""")

    op.execute("""
    CREATE FUNCTION sessions.verify_live_session(p_principal uuid, p_session_id uuid)
    RETURNS boolean
    LANGUAGE sql SECURITY DEFINER SET search_path=pg_catalog AS $$
      SELECT EXISTS(
        SELECT 1
          FROM sessions.sessions s
          JOIN identity.principals p ON p.id = s.principal_id
         WHERE s.id = p_session_id
           AND s.principal_id = p_principal
           AND s.revoked_at IS NULL
           AND s.expires_at > infra.decision_time()
           AND p.state = 'active'
      )
    $$""")

    op.execute("""
    CREATE FUNCTION sessions.revoke_session(
      p_principal uuid,
      p_session_id uuid,
      p_reason text
    ) RETURNS boolean
    LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog AS $$
    DECLARE
      now_at timestamptz := infra.decision_time();
      fam uuid;
    BEGIN
      UPDATE sessions.sessions
         SET revoked_at = now_at, revoked_reason = p_reason
       WHERE id = p_session_id
         AND principal_id = p_principal
         AND revoked_at IS NULL
      RETURNING family_id INTO fam;

      IF NOT FOUND THEN
        RETURN false;
      END IF;

      UPDATE sessions.refresh_tokens
         SET revoked_at = COALESCE(revoked_at, now_at)
       WHERE family_id = fam AND revoked_at IS NULL;

      RETURN true;
    END;
    $$""")

    op.execute("""
    CREATE FUNCTION sessions.revoke_all_sessions(p_principal uuid, p_reason text)
    RETURNS uuid[]
    LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog AS $$
    DECLARE
      now_at timestamptz := infra.decision_time();
      revoked_ids uuid[];
    BEGIN
      WITH updated AS (
        UPDATE sessions.sessions
           SET revoked_at = now_at, revoked_reason = p_reason
         WHERE principal_id = p_principal
           AND revoked_at IS NULL
        RETURNING id
      )
      SELECT COALESCE(array_agg(id), ARRAY[]::uuid[]) INTO revoked_ids FROM updated;

      UPDATE sessions.refresh_tokens
         SET revoked_at = COALESCE(revoked_at, now_at)
       WHERE principal_id = p_principal AND revoked_at IS NULL;

      RETURN revoked_ids;
    END;
    $$""")

    op.execute("""
    CREATE FUNCTION sessions.get_me_profile(p_principal uuid)
    RETURNS TABLE(
      id uuid,
      email text,
      display_name text,
      zone text,
      state text,
      created_at timestamptz
    )
    LANGUAGE sql SECURITY DEFINER SET search_path=pg_catalog AS $$
      SELECT p.id, u.email_normalized, u.display_name, u.zone, p.state, p.created_at
        FROM identity.principals p
        JOIN identity.users u ON u.principal_id = p.id
       WHERE p.id = p_principal
         AND p.state = 'active'
    $$""")

    op.execute("""
    CREATE FUNCTION sessions.purge_expired_sessions(p_limit integer)
    RETURNS integer
    LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog AS $$
    DECLARE
      now_at timestamptz := infra.decision_time();
      removed integer;
    BEGIN
      WITH target AS (
        SELECT id
          FROM sessions.sessions
         WHERE (expires_at <= now_at - interval '24 hours')
            OR (revoked_at IS NOT NULL AND revoked_at <= now_at - interval '24 hours')
         ORDER BY created_at
         LIMIT GREATEST(1, LEAST(p_limit, 500))
      ),
      deleted AS (
        DELETE FROM sessions.sessions s
         USING target t
         WHERE s.id = t.id
        RETURNING s.id
      )
      SELECT count(*)::integer INTO removed FROM deleted;
      RETURN removed;
    END;
    $$""")

    for fn in (
        "login_lookup(text)",
        "record_login_failure(uuid)",
        "issue_session(uuid,uuid,uuid,uuid,bytea,text)",
        "rotate_refresh(bytea,uuid,bytea)",
        "revoke_session(uuid,uuid,text)",
        "revoke_all_sessions(uuid,text)",
        "get_me_profile(uuid)",
    ):
        op.execute(f"REVOKE ALL ON FUNCTION sessions.{fn} FROM PUBLIC")
        op.execute(f"GRANT EXECUTE ON FUNCTION sessions.{fn} TO api")

    op.execute("REVOKE ALL ON FUNCTION sessions.verify_live_session(uuid,uuid) FROM PUBLIC")
    op.execute("GRANT EXECUTE ON FUNCTION sessions.verify_live_session(uuid,uuid) TO api, worker")

    op.execute("REVOKE ALL ON FUNCTION sessions.purge_expired_sessions(integer) FROM PUBLIC")
    op.execute(
        "GRANT EXECUTE ON FUNCTION sessions.purge_expired_sessions(integer) TO worker, rise_purge"
    )


def downgrade() -> None:
    if os.getenv("APP_ENV") != "test":
        raise RuntimeError("disposable test database only")
    for fn in (
        "purge_expired_sessions(integer)",
        "get_me_profile(uuid)",
        "revoke_all_sessions(uuid,text)",
        "revoke_session(uuid,uuid,text)",
        "verify_live_session(uuid,uuid)",
        "rotate_refresh(bytea,uuid,bytea)",
        "issue_session(uuid,uuid,uuid,uuid,bytea,text)",
        "record_login_failure(uuid)",
        "login_lookup(text)",
    ):
        op.execute(f"DROP FUNCTION sessions.{fn}")
    for name in ("login_failures", "refresh_tokens", "sessions"):
        op.drop_table(name, schema="sessions")
    op.execute("DROP SCHEMA sessions")
