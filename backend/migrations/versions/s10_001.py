"""Identity principals, users, terms acceptances, OTP challenges and narrow pre-auth routines."""

import os

import sqlalchemy as sa
from alembic import op

from app.core.db.runtime import metadata
from app.domains.identity.schema_v1 import tables

revision = "s10_001"
down_revision = "s07_001"


def upgrade() -> None:
    op.execute("CREATE SCHEMA identity")
    op.execute("GRANT USAGE ON SCHEMA identity TO api, worker, restricted_admin, rise_purge")
    principals, users, terms, challenges = tables(
        sa.MetaData(naming_convention=metadata.naming_convention)
    )
    bind = op.get_bind()
    for table in (principals, users, terms, challenges):
        table.create(bind)
        op.execute(f"ALTER TABLE identity.{table.name} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE identity.{table.name} FORCE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY {table.name}_owner ON identity.{table.name} "
            "TO rise_owner USING (true) WITH CHECK (true)"
        )

    op.execute("""
    CREATE FUNCTION identity.register_pending(
      p_principal uuid,
      p_email text,
      p_password_hash text,
      p_display_name text,
      p_zone text,
      p_terms_id uuid,
      p_terms_version text,
      p_challenge_id uuid
    ) RETURNS TABLE(principal_id uuid, challenge_id uuid, generation bigint, outcome text)
    LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog AS $$
    DECLARE
      now_at timestamptz := infra.decision_time();
      existing_id uuid;
      existing_state text;
      existing_challenge uuid;
      existing_gen bigint;
      resend_at timestamptz;
    BEGIN
      IF p_principal IS NULL OR p_email IS NULL OR p_password_hash IS NULL
        OR p_display_name IS NULL OR p_zone IS NULL OR p_terms_id IS NULL
        OR p_terms_version IS NULL OR p_challenge_id IS NULL THEN
        RAISE EXCEPTION 'invalid registration input' USING ERRCODE='22023';
      END IF;

      PERFORM pg_advisory_xact_lock(hashtextextended('identity.email:' || p_email, 0));

      SELECT u.principal_id, p.state
        INTO existing_id, existing_state
        FROM identity.users u
        JOIN identity.principals p ON p.id = u.principal_id
       WHERE u.email_normalized = p_email
         FOR UPDATE OF p;

      IF NOT FOUND THEN
        INSERT INTO identity.principals(id, kind, state, created_at, expires_at)
          VALUES (p_principal, 'user', 'pending', now_at, now_at + interval '24 hours');
        INSERT INTO identity.users(
          principal_id, email_normalized, password_hash, display_name, zone, adult_confirmed,
          created_at, updated_at
        ) VALUES (
          p_principal, p_email, p_password_hash, p_display_name, p_zone, true, now_at, now_at
        );
        INSERT INTO identity.terms_acceptances(id, principal_id, terms_version, accepted_at)
          VALUES (p_terms_id, p_principal, p_terms_version, now_at);
        INSERT INTO identity.otp_challenges(
          id, principal_id, purpose, generation, code_digest, attempts, max_attempts,
          resend_available_at, expires_at, consumed_at, created_at
        ) VALUES (
          p_challenge_id, p_principal, 'register_verify', 1, NULL, 0, 5,
          now_at + interval '60 seconds', now_at + interval '10 minutes', NULL, now_at
        );
        RETURN QUERY SELECT p_principal, p_challenge_id, 1::bigint, 'created'::text;
        RETURN;
      END IF;

      IF existing_state <> 'pending' THEN
        RETURN QUERY SELECT existing_id, NULL::uuid, 0::bigint, 'existing'::text;
        RETURN;
      END IF;

      SELECT c.id, c.generation, c.resend_available_at
        INTO existing_challenge, existing_gen, resend_at
        FROM identity.otp_challenges c
       WHERE c.principal_id = existing_id AND c.purpose = 'register_verify'
         FOR UPDATE;

      IF NOT FOUND THEN
        INSERT INTO identity.otp_challenges(
          id, principal_id, purpose, generation, code_digest, attempts, max_attempts,
          resend_available_at, expires_at, consumed_at, created_at
        ) VALUES (
          p_challenge_id, existing_id, 'register_verify', 1, NULL, 0, 5,
          now_at + interval '60 seconds', now_at + interval '10 minutes', NULL, now_at
        );
        UPDATE identity.principals
           SET expires_at = now_at + interval '24 hours'
         WHERE id = existing_id AND state = 'pending';
        RETURN QUERY SELECT existing_id, p_challenge_id, 1::bigint, 'resent'::text;
        RETURN;
      END IF;

      IF resend_at > now_at THEN
        RETURN QUERY SELECT existing_id, existing_challenge, existing_gen, 'cooldown'::text;
        RETURN;
      END IF;

      UPDATE identity.principals
         SET expires_at = now_at + interval '24 hours'
       WHERE id = existing_id AND state = 'pending';

      UPDATE identity.otp_challenges
         SET generation = identity.otp_challenges.generation + 1,
             code_digest = NULL,
             attempts = 0,
             consumed_at = NULL,
             resend_available_at = now_at + interval '60 seconds',
             expires_at = now_at + interval '10 minutes'
       WHERE id = existing_challenge
      RETURNING identity.otp_challenges.generation INTO existing_gen;

      RETURN QUERY SELECT existing_id, existing_challenge, existing_gen, 'resent'::text;
    END $$""")

    op.execute("""
    CREATE FUNCTION identity.request_otp(p_email text, p_purpose text)
    RETURNS TABLE(principal_id uuid, challenge_id uuid, generation bigint, outcome text)
    LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog AS $$
    DECLARE
      now_at timestamptz := infra.decision_time();
      target_id uuid;
      target_state text;
      chal_id uuid;
      chal_gen bigint;
      resend_at timestamptz;
    BEGIN
      IF p_purpose <> 'register_verify' OR p_email IS NULL THEN
        RAISE EXCEPTION 'invalid otp request' USING ERRCODE='22023';
      END IF;

      SELECT u.principal_id, p.state
        INTO target_id, target_state
        FROM identity.users u
        JOIN identity.principals p ON p.id = u.principal_id
       WHERE u.email_normalized = p_email
         FOR UPDATE OF p;

      IF NOT FOUND OR target_state <> 'pending' THEN
        RETURN QUERY SELECT NULL::uuid, NULL::uuid, 0::bigint, 'ignored'::text;
        RETURN;
      END IF;

      SELECT c.id, c.generation, c.resend_available_at
        INTO chal_id, chal_gen, resend_at
        FROM identity.otp_challenges c
       WHERE c.principal_id = target_id AND c.purpose = p_purpose
         FOR UPDATE;

      IF NOT FOUND THEN
        RETURN QUERY SELECT NULL::uuid, NULL::uuid, 0::bigint, 'ignored'::text;
        RETURN;
      END IF;

      IF resend_at > now_at THEN
        RETURN QUERY SELECT target_id, chal_id, chal_gen, 'cooldown'::text;
        RETURN;
      END IF;

      UPDATE identity.otp_challenges
         SET generation = identity.otp_challenges.generation + 1,
             code_digest = NULL,
             attempts = 0,
             consumed_at = NULL,
             resend_available_at = now_at + interval '60 seconds',
             expires_at = now_at + interval '10 minutes'
       WHERE id = chal_id
      RETURNING identity.otp_challenges.generation INTO chal_gen;

      RETURN QUERY SELECT target_id, chal_id, chal_gen, 'issued'::text;
    END $$""")

    op.execute("""
    CREATE FUNCTION identity.challenge_context(p_email text, p_purpose text)
    RETURNS TABLE(principal_id uuid, generation bigint)
    LANGUAGE sql SECURITY DEFINER SET search_path=pg_catalog AS $$
      SELECT p.id, c.generation
        FROM identity.users u
        JOIN identity.principals p ON p.id = u.principal_id
        JOIN identity.otp_challenges c ON c.principal_id = p.id AND c.purpose = p_purpose
       WHERE u.email_normalized = p_email
         AND p.state = 'pending'
    $$""")

    op.execute("""
    CREATE FUNCTION identity.stamp_otp_digest(
      p_principal uuid,
      p_purpose text,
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
      IF p_purpose <> 'register_verify' OR octet_length(p_digest) IS DISTINCT FROM 32 THEN
        RAISE EXCEPTION 'invalid otp digest' USING ERRCODE='22023';
      END IF;

      SELECT p.state, u.email_normalized
        INTO target_state, target_email
        FROM identity.principals p
        JOIN identity.users u ON u.principal_id = p.id
       WHERE p.id = p_principal
         FOR UPDATE OF p;

      IF NOT FOUND OR target_state <> 'pending' THEN
        RETURN QUERY SELECT false, NULL::text;
        RETURN;
      END IF;

      SELECT c.id, c.generation, c.expires_at, c.consumed_at
        INTO chal_id, chal_gen, chal_exp, chal_consumed
        FROM identity.otp_challenges c
       WHERE c.principal_id = p_principal AND c.purpose = p_purpose
         FOR UPDATE;

      IF NOT FOUND OR chal_gen <> p_generation
        OR chal_consumed IS NOT NULL OR chal_exp <= now_at THEN
        RETURN QUERY SELECT false, NULL::text;
        RETURN;
      END IF;

      UPDATE identity.otp_challenges SET code_digest = p_digest WHERE id = chal_id;
      RETURN QUERY SELECT true, target_email;
    END $$""")

    op.execute("""
    CREATE FUNCTION identity.verify_otp(p_email text, p_purpose text, p_digest bytea)
    RETURNS TABLE(verified boolean, reason text, principal_id uuid)
    LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog AS $$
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
      IF p_purpose <> 'register_verify' OR octet_length(p_digest) IS DISTINCT FROM 32 THEN
        RAISE EXCEPTION 'invalid verify input' USING ERRCODE='22023';
      END IF;

      SELECT u.principal_id, p.state
        INTO target_id, target_state
        FROM identity.users u
        JOIN identity.principals p ON p.id = u.principal_id
       WHERE u.email_normalized = p_email
         FOR UPDATE OF p;

      IF NOT FOUND OR target_state <> 'pending' THEN
        RETURN QUERY SELECT false, 'denied'::text, NULL::uuid;
        RETURN;
      END IF;

      SELECT c.id, c.code_digest, c.attempts, c.max_attempts, c.expires_at, c.consumed_at
        INTO chal_id, chal_digest, chal_attempts, chal_max, chal_exp, chal_consumed
        FROM identity.otp_challenges c
       WHERE c.principal_id = target_id AND c.purpose = p_purpose
         FOR UPDATE;

      IF NOT FOUND OR chal_consumed IS NOT NULL THEN
        RETURN QUERY SELECT false, 'denied'::text, NULL::uuid;
        RETURN;
      END IF;

      IF chal_attempts >= chal_max THEN
        RETURN QUERY SELECT false, 'locked'::text, NULL::uuid;
        RETURN;
      END IF;

      IF chal_exp <= now_at THEN
        RETURN QUERY SELECT false, 'expired'::text, NULL::uuid;
        RETURN;
      END IF;

      IF chal_digest IS NULL OR chal_digest IS DISTINCT FROM p_digest THEN
        UPDATE identity.otp_challenges
           SET attempts = identity.otp_challenges.attempts + 1
         WHERE id = chal_id
        RETURNING identity.otp_challenges.attempts INTO chal_attempts;
        IF chal_attempts >= chal_max THEN
          RETURN QUERY SELECT false, 'locked'::text, NULL::uuid;
        ELSE
          RETURN QUERY SELECT false, 'mismatch'::text, NULL::uuid;
        END IF;
        RETURN;
      END IF;

      UPDATE identity.otp_challenges SET consumed_at = now_at WHERE id = chal_id;
      UPDATE identity.principals
         SET state = 'active', activated_at = now_at, expires_at = NULL
       WHERE id = target_id;

      RETURN QUERY SELECT true, 'activated'::text, target_id;
    END $$""")

    op.execute("""
    CREATE FUNCTION identity.purge_expired_pending(p_limit integer DEFAULT 100)
    RETURNS integer
    LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog AS $$
    DECLARE
      now_at timestamptz := infra.decision_time();
      deleted_count integer := 0;
    BEGIN
      WITH stale AS (
        SELECT id FROM identity.principals
         WHERE state = 'pending' AND expires_at <= now_at
         ORDER BY expires_at
         LIMIT greatest(1, least(p_limit, 500))
         FOR UPDATE SKIP LOCKED
      )
      DELETE FROM identity.principals p USING stale s WHERE p.id = s.id;
      GET DIAGNOSTICS deleted_count = ROW_COUNT;

      DELETE FROM identity.otp_challenges
       WHERE expires_at <= now_at AND consumed_at IS NULL;

      RETURN deleted_count;
    END $$""")

    op.execute("""
    CREATE FUNCTION identity.principal_state(p_principal uuid)
    RETURNS text
    LANGUAGE sql SECURITY DEFINER SET search_path=pg_catalog AS $$
      SELECT state FROM identity.principals WHERE id = p_principal
    $$""")

    for fn in (
        "register_pending(uuid,text,text,text,text,uuid,text,uuid)",
        "request_otp(text,text)",
        "challenge_context(text,text)",
        "verify_otp(text,text,bytea)",
    ):
        op.execute(f"REVOKE ALL ON FUNCTION identity.{fn} FROM PUBLIC")
        op.execute(f"GRANT EXECUTE ON FUNCTION identity.{fn} TO api")

    for fn in (
        "stamp_otp_digest(uuid,text,bigint,bytea)",
        "purge_expired_pending(integer)",
    ):
        op.execute(f"REVOKE ALL ON FUNCTION identity.{fn} FROM PUBLIC")
        op.execute(f"GRANT EXECUTE ON FUNCTION identity.{fn} TO worker")

    op.execute("REVOKE ALL ON FUNCTION identity.principal_state(uuid) FROM PUBLIC")
    op.execute("GRANT EXECUTE ON FUNCTION identity.principal_state(uuid) TO api, worker")


def downgrade() -> None:
    if os.getenv("APP_ENV") != "test":
        raise RuntimeError("disposable test database only")
    for fn in (
        "principal_state(uuid)",
        "purge_expired_pending(integer)",
        "verify_otp(text,text,bytea)",
        "stamp_otp_digest(uuid,text,bigint,bytea)",
        "challenge_context(text,text)",
        "request_otp(text,text)",
        "register_pending(uuid,text,text,text,text,uuid,text,uuid)",
    ):
        op.execute(f"DROP FUNCTION identity.{fn}")
    for name in ("otp_challenges", "terms_acceptances", "users", "principals"):
        op.drop_table(name, schema="identity")
    op.execute("DROP SCHEMA identity")
