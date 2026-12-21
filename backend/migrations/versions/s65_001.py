"""S65 web account-deletion OTP purpose, single-use web_deletion_grants, and atomic confirm."""

import os

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "s65_001"
down_revision = "s64_001"
branch_labels = None
depends_on = None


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
        "purpose IN ('register_verify', 'password_reset', 'account_deletion')",
        schema="identity",
    )

    op.create_table(
        "web_deletion_grants",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "principal_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("identity.principals.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("grant_digest", sa.LargeBinary(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("transaction_timestamp()"),
        ),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("consumed_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint("grant_digest", name="uq_web_deletion_grants_digest"),
        sa.CheckConstraint("octet_length(grant_digest) = 32", name="grant_digest"),
        sa.CheckConstraint(
            "expires_at > created_at AND expires_at <= created_at + interval '5 minutes'",
            name="expiry_window",
        ),
        schema="erasure",
    )
    op.create_index(
        "ix_web_deletion_grants_principal",
        "web_deletion_grants",
        ["principal_id"],
        schema="erasure",
    )
    op.create_index(
        "ix_web_deletion_grants_expiry",
        "web_deletion_grants",
        ["expires_at"],
        schema="erasure",
    )
    op.execute("ALTER TABLE erasure.web_deletion_grants ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE erasure.web_deletion_grants FORCE ROW LEVEL SECURITY")
    op.execute(
        "CREATE POLICY web_deletion_grants_owner ON erasure.web_deletion_grants "
        "TO rise_owner USING (true) WITH CHECK (true)"
    )

    op.execute("""
    CREATE FUNCTION identity.request_deletion_otp(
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
        RAISE EXCEPTION 'invalid deletion otp request' USING ERRCODE='22023';
      END IF;

      PERFORM pg_advisory_xact_lock(hashtextextended('identity.deletion:' || p_email, 0));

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
       WHERE c.principal_id = target_id AND c.purpose = 'account_deletion'
         FOR UPDATE;

      IF NOT FOUND THEN
        INSERT INTO identity.otp_challenges(
          id, principal_id, purpose, generation, code_digest, attempts, max_attempts,
          resend_available_at, expires_at, consumed_at, created_at
        ) VALUES (
          p_challenge_id, target_id, 'account_deletion', 1, NULL, 0, 5,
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
    CREATE FUNCTION identity.stamp_deletion_otp_digest(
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
       WHERE c.principal_id = p_principal AND c.purpose = 'account_deletion'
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
    CREATE FUNCTION identity.deletion_challenge_context(p_email text)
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
               AND c.purpose = 'account_deletion'
               AND c.consumed_at IS NULL
               AND c.expires_at > infra.decision_time()
               AND c.attempts < c.max_attempts
               AND c.code_digest IS NOT NULL
             ) AS is_active
        FROM identity.users u
        JOIN identity.principals p ON p.id = u.principal_id
        JOIN identity.otp_challenges c
          ON c.principal_id = p.id AND c.purpose = 'account_deletion'
       WHERE u.email_normalized = p_email
    $$""")

    op.execute("""
    CREATE FUNCTION identity.verify_deletion_otp(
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
        RAISE EXCEPTION 'invalid deletion verify input' USING ERRCODE='22023';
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
       WHERE c.principal_id = target_id AND c.purpose = 'account_deletion'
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

      UPDATE erasure.web_deletion_grants
         SET consumed_at = now_at
       WHERE principal_id = target_id AND consumed_at IS NULL;

      INSERT INTO erasure.web_deletion_grants(
        id, principal_id, grant_digest, created_at, expires_at, consumed_at
      ) VALUES (
        p_grant_id, target_id, p_grant_digest, now_at, now_at + interval '5 minutes', NULL
      );

      RETURN QUERY SELECT target_id, 'verified'::text;
    END;
    $$""")

    op.execute("""
    CREATE FUNCTION erasure.confirm_web_deletion(
      p_grant_digest bytea,
      p_req_id uuid,
      p_receipt_digest text,
      p_expires timestamptz
    ) RETURNS TABLE(principal_id uuid, outcome text)
    LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog AS $$
    #variable_conflict use_column
    DECLARE
      now_at timestamptz := infra.decision_time();
      g_id uuid;
      g_principal uuid;
      g_exp timestamptz;
      g_consumed timestamptz;
      p_state text;
      has_owned boolean;
    BEGIN
      IF p_grant_digest IS NULL OR octet_length(p_grant_digest) <> 32
         OR p_req_id IS NULL OR p_receipt_digest IS NULL OR p_expires IS NULL THEN
        RAISE EXCEPTION 'invalid web deletion confirm input' USING ERRCODE='22023';
      END IF;

      SELECT g.id, g.principal_id, g.expires_at, g.consumed_at
        INTO g_id, g_principal, g_exp, g_consumed
        FROM erasure.web_deletion_grants g
       WHERE g.grant_digest = p_grant_digest
         FOR UPDATE;

      IF NOT FOUND THEN
        RETURN QUERY SELECT NULL::uuid, 'invalid'::text;
        RETURN;
      END IF;

      SELECT p.state INTO p_state
        FROM identity.principals p
       WHERE p.id = g_principal
         FOR UPDATE;

      IF NOT FOUND OR p_state <> 'active' OR g_consumed IS NOT NULL OR g_exp <= now_at THEN
        RETURN QUERY SELECT g_principal, 'invalid'::text;
        RETURN;
      END IF;

      UPDATE erasure.web_deletion_grants SET consumed_at = now_at WHERE id = g_id;

      SELECT EXISTS (SELECT 1 FROM erasure.fetch_owned_circles(g_principal)) INTO has_owned;
      IF has_owned THEN
        RETURN QUERY SELECT g_principal, 'transfer_required'::text;
        RETURN;
      END IF;

      PERFORM erasure.begin_deletion(g_principal, p_req_id, p_receipt_digest, p_expires);
      RETURN QUERY SELECT g_principal, 'accepted'::text;
    END;
    $$""")

    op.execute("""
    CREATE FUNCTION erasure.purge_expired_web_deletion_grants(p_limit integer)
    RETURNS integer
    LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog AS $$
    DECLARE
      now_at timestamptz := infra.decision_time();
      removed integer;
    BEGIN
      WITH target AS (
        SELECT id
          FROM erasure.web_deletion_grants
         WHERE expires_at <= now_at - interval '24 hours'
            OR (consumed_at IS NOT NULL AND consumed_at <= now_at - interval '24 hours')
         ORDER BY created_at
         LIMIT GREATEST(1, LEAST(p_limit, 500))
      ),
      deleted AS (
        DELETE FROM erasure.web_deletion_grants g
         USING target t
         WHERE g.id = t.id
        RETURNING g.id
      )
      SELECT count(*)::integer INTO removed FROM deleted;
      RETURN removed;
    END;
    $$""")

    for fn in (
        "request_deletion_otp(text,uuid)",
        "deletion_challenge_context(text)",
        "verify_deletion_otp(text,bytea,uuid,bytea)",
    ):
        op.execute(f"REVOKE ALL ON FUNCTION identity.{fn} FROM PUBLIC")
        op.execute(f"GRANT EXECUTE ON FUNCTION identity.{fn} TO api")

    op.execute(
        "REVOKE ALL ON FUNCTION identity.stamp_deletion_otp_digest(uuid,bigint,bytea) FROM PUBLIC"
    )
    op.execute(
        "GRANT EXECUTE ON FUNCTION identity.stamp_deletion_otp_digest(uuid,bigint,bytea) TO worker"
    )

    op.execute(
        "REVOKE ALL ON FUNCTION erasure.confirm_web_deletion(bytea,uuid,text,timestamptz) "
        "FROM PUBLIC"
    )
    op.execute(
        "GRANT EXECUTE ON FUNCTION erasure.confirm_web_deletion(bytea,uuid,text,timestamptz) TO api"
    )

    op.execute(
        "REVOKE ALL ON FUNCTION erasure.purge_expired_web_deletion_grants(integer) FROM PUBLIC"
    )
    op.execute(
        "GRANT EXECUTE ON FUNCTION erasure.purge_expired_web_deletion_grants(integer) "
        "TO worker, rise_purge"
    )


def downgrade() -> None:
    if os.getenv("APP_ENV") != "test":
        raise RuntimeError("disposable test database only")
    op.execute("DROP FUNCTION IF EXISTS erasure.purge_expired_web_deletion_grants(integer)")
    op.execute("DROP FUNCTION IF EXISTS erasure.confirm_web_deletion(bytea,uuid,text,timestamptz)")
    for fn in (
        "verify_deletion_otp(text,bytea,uuid,bytea)",
        "deletion_challenge_context(text)",
        "stamp_deletion_otp_digest(uuid,bigint,bytea)",
        "request_deletion_otp(text,uuid)",
    ):
        op.execute(f"DROP FUNCTION IF EXISTS identity.{fn}")
    op.drop_table("web_deletion_grants", schema="erasure")
    op.execute("DELETE FROM identity.otp_challenges WHERE purpose = 'account_deletion'")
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
