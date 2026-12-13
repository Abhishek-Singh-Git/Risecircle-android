"""Password recovery reset_grants, reset OTP purpose, and atomic reset + revocation routines."""

import os

import sqlalchemy as sa
from alembic import op

from app.core.db.runtime import metadata
from app.domains.identity.recovery.schema_v1 import tables as recovery_tables
from app.domains.identity.schema_v1 import tables as identity_tables

revision = "s12_001"
down_revision = "s11_001"


def upgrade() -> None:
    op.drop_constraint(
        "purpose",
        "otp_challenges",
        schema="identity",
        type_="check",
    )
    op.create_check_constraint(
        "purpose",
        "otp_challenges",
        "purpose IN ('register_verify', 'password_reset')",
        schema="identity",
    )

    local_meta = sa.MetaData(naming_convention=metadata.naming_convention)
    identity_tables(local_meta)
    (reset_grants,) = recovery_tables(local_meta)
    bind = op.get_bind()
    reset_grants.create(bind)
    op.execute("ALTER TABLE identity.reset_grants ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE identity.reset_grants FORCE ROW LEVEL SECURITY")
    op.execute(
        "CREATE POLICY reset_grants_owner ON identity.reset_grants "
        "TO rise_owner USING (true) WITH CHECK (true)"
    )

    op.execute("""
    CREATE FUNCTION identity.request_password_reset(
      p_email text,
      p_challenge_id uuid
    ) RETURNS TABLE(principal_id uuid, challenge_id uuid, generation bigint, outcome text)
    LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog AS $$
    #variable_conflict use_column
    DECLARE
      now_at timestamptz := infra.decision_time();
      target_id uuid;
      target_state text;
      chal_id uuid;
      chal_gen bigint;
      resend_at timestamptz;
    BEGIN
      IF p_email IS NULL OR p_challenge_id IS NULL THEN
        RAISE EXCEPTION 'invalid reset request' USING ERRCODE='22023';
      END IF;

      PERFORM pg_advisory_xact_lock(hashtextextended('identity.reset:' || p_email, 0));

      SELECT u.principal_id, p.state
        INTO target_id, target_state
        FROM identity.users u
        JOIN identity.principals p ON p.id = u.principal_id
       WHERE u.email_normalized = p_email
         FOR SHARE OF p;

      IF NOT FOUND OR target_state <> 'active' THEN
        RETURN QUERY SELECT NULL::uuid, NULL::uuid, 0::bigint, 'ignored'::text;
        RETURN;
      END IF;

      SELECT c.id, c.generation, c.resend_available_at
        INTO chal_id, chal_gen, resend_at
        FROM identity.otp_challenges c
       WHERE c.principal_id = target_id AND c.purpose = 'password_reset'
         FOR UPDATE;

      IF NOT FOUND THEN
        INSERT INTO identity.otp_challenges(
          id, principal_id, purpose, generation, code_digest, attempts, max_attempts,
          resend_available_at, expires_at, consumed_at, created_at
        ) VALUES (
          p_challenge_id, target_id, 'password_reset', 1, NULL, 0, 5,
          now_at + interval '60 seconds', now_at + interval '10 minutes', NULL, now_at
        );
        RETURN QUERY SELECT target_id, p_challenge_id, 1::bigint, 'issued'::text;
        RETURN;
      END IF;

      IF resend_at > now_at THEN
        RETURN QUERY SELECT target_id, chal_id, chal_gen, 'cooldown'::text;
        RETURN;
      END IF;

      chal_gen := chal_gen + 1;
      UPDATE identity.otp_challenges
         SET generation = chal_gen,
             code_digest = NULL,
             attempts = 0,
             consumed_at = NULL,
             resend_available_at = now_at + interval '60 seconds',
             expires_at = now_at + interval '10 minutes'
       WHERE id = chal_id;

      RETURN QUERY SELECT target_id, chal_id, chal_gen, 'issued'::text;
    END;
    $$""")

    op.execute("""
    CREATE FUNCTION identity.stamp_reset_otp_digest(
      p_principal uuid,
      p_generation bigint,
      p_digest bytea
    ) RETURNS TABLE(accepted boolean, email_normalized text)
    LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog AS $$
    DECLARE
      now_at timestamptz := infra.decision_time();
      target_state text;
      target_email text;
      chal_id uuid;
      chal_gen bigint;
      chal_exp timestamptz;
      chal_consumed timestamptz;
    BEGIN
      IF p_principal IS NULL OR p_digest IS NULL OR octet_length(p_digest) <> 32 THEN
        RAISE EXCEPTION 'invalid otp digest' USING ERRCODE='22023';
      END IF;

      SELECT p.state, u.email_normalized
        INTO target_state, target_email
        FROM identity.principals p
        JOIN identity.users u ON u.principal_id = p.id
       WHERE p.id = p_principal
         FOR SHARE OF p;

      IF NOT FOUND OR target_state <> 'active' THEN
        RETURN QUERY SELECT false, NULL::text;
        RETURN;
      END IF;

      SELECT c.id, c.generation, c.expires_at, c.consumed_at
        INTO chal_id, chal_gen, chal_exp, chal_consumed
        FROM identity.otp_challenges c
       WHERE c.principal_id = p_principal AND c.purpose = 'password_reset'
         FOR UPDATE;

      IF NOT FOUND OR chal_gen <> p_generation
         OR chal_consumed IS NOT NULL OR chal_exp <= now_at THEN
        RETURN QUERY SELECT false, NULL::text;
        RETURN;
      END IF;

      UPDATE identity.otp_challenges SET code_digest = p_digest WHERE id = chal_id;
      RETURN QUERY SELECT true, target_email;
    END;
    $$""")

    op.execute("""
    CREATE FUNCTION identity.reset_challenge_context(p_email text)
    RETURNS TABLE(
      principal_id uuid,
      challenge_id uuid,
      generation bigint,
      is_active boolean
    )
    LANGUAGE sql SECURITY DEFINER SET search_path=pg_catalog AS $$
      SELECT p.id,
             c.id,
             c.generation,
             (
               p.state = 'active'
               AND c.purpose = 'password_reset'
               AND c.consumed_at IS NULL
               AND c.expires_at > infra.decision_time()
               AND c.attempts < c.max_attempts
               AND c.code_digest IS NOT NULL
             ) AS is_active
        FROM identity.users u
        JOIN identity.principals p ON p.id = u.principal_id
        JOIN identity.otp_challenges c
          ON c.principal_id = p.id AND c.purpose = 'password_reset'
       WHERE u.email_normalized = p_email
    $$""")

    op.execute("""
    CREATE FUNCTION identity.verify_password_reset_otp(
      p_email text,
      p_code_digest bytea,
      p_grant_id uuid,
      p_grant_digest bytea
    ) RETURNS TABLE(principal_id uuid, outcome text)
    LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog AS $$
    #variable_conflict use_column
    DECLARE
      now_at timestamptz := infra.decision_time();
      target_id uuid;
      target_state text;
      chal_id uuid;
      chal_digest bytea;
      chal_attempts smallint;
      chal_max smallint;
      chal_exp timestamptz;
      chal_consumed timestamptz;
    BEGIN
      IF p_email IS NULL OR p_code_digest IS NULL OR octet_length(p_code_digest) <> 32
         OR p_grant_id IS NULL OR p_grant_digest IS NULL OR octet_length(p_grant_digest) <> 32 THEN
        RAISE EXCEPTION 'invalid reset verify input' USING ERRCODE='22023';
      END IF;

      SELECT u.principal_id, p.state
        INTO target_id, target_state
        FROM identity.users u
        JOIN identity.principals p ON p.id = u.principal_id
       WHERE u.email_normalized = p_email
         FOR SHARE OF p;

      IF NOT FOUND OR target_state <> 'active' THEN
        RETURN QUERY SELECT NULL::uuid, 'invalid'::text;
        RETURN;
      END IF;

      SELECT c.id, c.code_digest, c.attempts, c.max_attempts, c.expires_at, c.consumed_at
        INTO chal_id, chal_digest, chal_attempts, chal_max, chal_exp, chal_consumed
        FROM identity.otp_challenges c
       WHERE c.principal_id = target_id AND c.purpose = 'password_reset'
         FOR UPDATE;

      IF NOT FOUND OR chal_consumed IS NOT NULL OR chal_exp <= now_at
         OR chal_digest IS NULL THEN
        RETURN QUERY SELECT target_id, 'invalid'::text;
        RETURN;
      END IF;

      IF chal_attempts >= chal_max THEN
        RETURN QUERY SELECT target_id, 'locked'::text;
        RETURN;
      END IF;

      IF chal_digest <> p_code_digest THEN
        chal_attempts := chal_attempts + 1;
        UPDATE identity.otp_challenges SET attempts = chal_attempts WHERE id = chal_id;
        IF chal_attempts >= chal_max THEN
          RETURN QUERY SELECT target_id, 'locked'::text;
        ELSE
          RETURN QUERY SELECT target_id, 'mismatch'::text;
        END IF;
        RETURN;
      END IF;

      UPDATE identity.otp_challenges SET consumed_at = now_at WHERE id = chal_id;

      UPDATE identity.reset_grants
         SET consumed_at = now_at
       WHERE principal_id = target_id AND consumed_at IS NULL;

      INSERT INTO identity.reset_grants(
        id, principal_id, grant_digest, created_at, expires_at, consumed_at
      ) VALUES (
        p_grant_id, target_id, p_grant_digest, now_at, now_at + interval '5 minutes', NULL
      );

      RETURN QUERY SELECT target_id, 'verified'::text;
    END;
    $$""")

    op.execute("""
    CREATE FUNCTION identity.confirm_password_reset(
      p_grant_digest bytea,
      p_password_hash text
    ) RETURNS TABLE(
      principal_id uuid,
      new_version bigint,
      revoked_session_ids uuid[],
      outcome text
    )
    LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog AS $$
    #variable_conflict use_column
    DECLARE
      now_at timestamptz := infra.decision_time();
      g_id uuid;
      g_principal uuid;
      g_exp timestamptz;
      g_consumed timestamptz;
      p_state text;
      next_ver bigint;
      revoked_ids uuid[];
    BEGIN
      IF p_grant_digest IS NULL OR octet_length(p_grant_digest) <> 32
         OR p_password_hash IS NULL THEN
        RAISE EXCEPTION 'invalid confirm input' USING ERRCODE='22023';
      END IF;

      SELECT g.id, g.principal_id, g.expires_at, g.consumed_at
        INTO g_id, g_principal, g_exp, g_consumed
        FROM identity.reset_grants g
       WHERE g.grant_digest = p_grant_digest
         FOR UPDATE;

      IF NOT FOUND THEN
        RETURN QUERY SELECT NULL::uuid, 0::bigint, ARRAY[]::uuid[], 'invalid'::text;
        RETURN;
      END IF;

      SELECT p.state INTO p_state
        FROM identity.principals p
       WHERE p.id = g_principal
         FOR UPDATE;

      IF NOT FOUND OR p_state <> 'active' OR g_consumed IS NOT NULL OR g_exp <= now_at THEN
        RETURN QUERY SELECT g_principal, 0::bigint, ARRAY[]::uuid[], 'invalid'::text;
        RETURN;
      END IF;

      PERFORM 1 FROM identity.users u WHERE u.principal_id = g_principal FOR UPDATE;

      UPDATE identity.reset_grants SET consumed_at = now_at WHERE id = g_id;

      UPDATE identity.users
         SET password_hash = p_password_hash,
             version = version + 1,
             updated_at = now_at
       WHERE principal_id = g_principal
       RETURNING version INTO next_ver;

      DELETE FROM sessions.login_failures WHERE principal_id = g_principal;

      SELECT sessions.revoke_all_sessions(g_principal, 'password_reset') INTO revoked_ids;

      RETURN QUERY SELECT g_principal, next_ver, COALESCE(revoked_ids, ARRAY[]::uuid[]),
                          'reset'::text;
    END;
    $$""")

    op.execute("""
    CREATE FUNCTION identity.purge_expired_reset_grants(p_limit integer)
    RETURNS integer
    LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog AS $$
    DECLARE
      now_at timestamptz := infra.decision_time();
      removed integer;
    BEGIN
      WITH target AS (
        SELECT id
          FROM identity.reset_grants
         WHERE expires_at <= now_at - interval '24 hours'
            OR (consumed_at IS NOT NULL AND consumed_at <= now_at - interval '24 hours')
         ORDER BY created_at
         LIMIT GREATEST(1, LEAST(p_limit, 500))
      ),
      deleted AS (
        DELETE FROM identity.reset_grants g
         USING target t
         WHERE g.id = t.id
        RETURNING g.id
      )
      SELECT count(*)::integer INTO removed FROM deleted;
      RETURN removed;
    END;
    $$""")

    for fn in (
        "request_password_reset(text,uuid)",
        "reset_challenge_context(text)",
        "verify_password_reset_otp(text,bytea,uuid,bytea)",
        "confirm_password_reset(bytea,text)",
    ):
        op.execute(f"REVOKE ALL ON FUNCTION identity.{fn} FROM PUBLIC")
        op.execute(f"GRANT EXECUTE ON FUNCTION identity.{fn} TO api")

    op.execute(
        "REVOKE ALL ON FUNCTION identity.stamp_reset_otp_digest(uuid,bigint,bytea) FROM PUBLIC"
    )
    op.execute(
        "GRANT EXECUTE ON FUNCTION identity.stamp_reset_otp_digest(uuid,bigint,bytea) TO worker"
    )

    op.execute("REVOKE ALL ON FUNCTION identity.purge_expired_reset_grants(integer) FROM PUBLIC")
    op.execute(
        "GRANT EXECUTE ON FUNCTION identity.purge_expired_reset_grants(integer) "
        "TO worker, rise_purge"
    )


def downgrade() -> None:
    if os.getenv("APP_ENV") != "test":
        raise RuntimeError("disposable test database only")
    for fn in (
        "purge_expired_reset_grants(integer)",
        "confirm_password_reset(bytea,text)",
        "verify_password_reset_otp(text,bytea,uuid,bytea)",
        "reset_challenge_context(text)",
        "stamp_reset_otp_digest(uuid,bigint,bytea)",
        "request_password_reset(text,uuid)",
    ):
        op.execute(f"DROP FUNCTION identity.{fn}")
    op.drop_table("reset_grants", schema="identity")
    op.drop_constraint(
        "purpose",
        "otp_challenges",
        schema="identity",
        type_="check",
    )
    op.create_check_constraint(
        "purpose",
        "otp_challenges",
        "purpose IN ('register_verify')",
        schema="identity",
    )
