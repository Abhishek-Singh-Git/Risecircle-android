"""S53 disputes without retained evidence and FORCE RLS."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "s53_001"
down_revision = "s52_001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("CREATE SCHEMA IF NOT EXISTS disputes")

    op.create_table(
        "disputes",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "attempt_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("challenges.challenge_attempts.id", ondelete="CASCADE"),
            nullable=False,
            unique=True,
        ),
        sa.Column(
            "opened_by",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("identity.principals.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "participant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("identity.principals.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "reviewer_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("identity.principals.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("initial_outcome", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False, server_default="open"),
        sa.Column("version", sa.BigInteger(), nullable=False, server_default="1"),
        sa.Column("statement_due_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("review_target_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("opened_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "initial_outcome IN ('passed', 'unreviewed_pass', 'failed')",
            name="ck_disputes_initial_outcome",
        ),
        sa.CheckConstraint(
            "status IN ('open', 'assigned', 'upheld', 'reversed', 'insufficient')",
            name="ck_disputes_status",
        ),
        schema="disputes",
    )

    op.create_table(
        "case_assignments",
        sa.Column(
            "case_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("disputes.disputes.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column(
            "admin_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("admin.admin_principals.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "assigned_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        schema="disputes",
    )

    op.create_table(
        "statements",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "case_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("disputes.disputes.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "party_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("identity.principals.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("role", sa.Text(), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.UniqueConstraint("case_id", "party_id", name="uq_disputes_statements_case_party"),
        sa.CheckConstraint("role IN ('appellant', 'respondent')", name="ck_statements_role"),
        sa.CheckConstraint("char_length(body) BETWEEN 1 AND 1000", name="ck_statements_len"),
        schema="disputes",
    )

    op.create_table(
        "case_decisions",
        sa.Column(
            "case_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("disputes.disputes.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column(
            "admin_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("admin.admin_principals.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("decision", sa.Text(), nullable=False),
        sa.Column("rationale", sa.Text(), nullable=False),
        sa.Column("resulting_outcome", sa.Text(), nullable=False),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "decision IN ('upheld', 'reversed', 'insufficient')",
            name="ck_case_decisions_decision",
        ),
        sa.CheckConstraint(
            "char_length(rationale) BETWEEN 1 AND 1000",
            name="ck_case_decisions_rationale",
        ),
        sa.CheckConstraint(
            "resulting_outcome IN ('passed', 'unreviewed_pass', 'failed')",
            name="ck_case_decisions_outcome",
        ),
        schema="disputes",
    )

    op.execute(
        """
        CREATE FUNCTION disputes.get_attempt_for_dispute(p_attempt uuid, p_actor uuid)
        RETURNS TABLE(
            participant_id uuid,
            reviewer_id uuid,
            outcome text,
            resolved_at timestamptz
        )
        LANGUAGE plpgsql
        STABLE
        SECURITY DEFINER
        SET search_path = pg_catalog, public
        AS $$
        DECLARE
            v_prev text := COALESCE(current_setting('rise.scope', true), '');
        BEGIN
            PERFORM set_config('rise.scope', 'worker:challenges', true);
            RETURN QUERY
            SELECT a.participant_id, a.reviewer_id, r.outcome, r.resolved_at
            FROM challenges.challenge_attempts a
            JOIN challenges.attempt_results r ON r.attempt_id = a.id
            WHERE a.id = p_attempt
              AND (a.participant_id = p_actor OR a.reviewer_id = p_actor)
              AND r.outcome IN ('passed', 'unreviewed_pass', 'failed');
            PERFORM set_config('rise.scope', v_prev, true);
        END;
        $$;

        CREATE FUNCTION disputes.is_case_party(p_case uuid, p_actor uuid)
        RETURNS boolean
        LANGUAGE sql
        STABLE
        SECURITY DEFINER
        SET search_path = pg_catalog, public
        AS $$
            SELECT EXISTS (
                SELECT 1 FROM disputes.disputes d
                WHERE d.id = p_case
                  AND (d.participant_id = p_actor OR d.reviewer_id = p_actor)
            );
        $$;

        CREATE FUNCTION disputes.apply_appeal_reversal(
            p_attempt uuid, p_outcome text, p_admin uuid, p_now timestamptz
        )
        RETURNS void
        LANGUAGE plpgsql
        SECURITY DEFINER
        SET search_path = pg_catalog, public
        AS $$
        DECLARE
            v_prev text := COALESCE(current_setting('rise.scope', true), '');
            v_state text;
            v_ver bigint;
            v_rev bigint;
        BEGIN
            PERFORM set_config('rise.scope', 'worker:challenges', true);
            SELECT state, version INTO v_state, v_ver
            FROM challenges.challenge_attempts WHERE id = p_attempt FOR UPDATE;

            UPDATE challenges.challenge_attempts
            SET state = p_outcome, version = v_ver + 1, settled_at = p_now
            WHERE id = p_attempt;

            INSERT INTO challenges.attempt_history
                (id, attempt_id, version, from_state, to_state, event_name, actor_id)
            VALUES (
                gen_random_uuid(), p_attempt, v_ver + 1,
                v_state, p_outcome, 'appeal_reversal', p_admin
            );

            SELECT revision + 1 INTO v_rev
            FROM challenges.attempt_results WHERE attempt_id = p_attempt;

            UPDATE challenges.attempt_results
            SET outcome = p_outcome, reason = 'appeal_reversal', source = 'appeal_reversal',
                revision = v_rev,
                qualification_date = CASE
                    WHEN p_outcome = 'unreviewed_pass' THEN p_now::date ELSE NULL
                END,
                resolved_at = p_now
            WHERE attempt_id = p_attempt;

            INSERT INTO challenges.result_revisions
                (id, attempt_id, revision, outcome, reason, source, actor_id)
            VALUES (
                gen_random_uuid(), p_attempt, v_rev,
                p_outcome, 'appeal_reversal', 'appeal_reversal', p_admin
            );

            PERFORM set_config('rise.scope', v_prev, true);
        END;
        $$;

        REVOKE ALL ON FUNCTION disputes.get_attempt_for_dispute(uuid, uuid) FROM PUBLIC;
        REVOKE ALL ON FUNCTION disputes.is_case_party(uuid, uuid) FROM PUBLIC;
        REVOKE ALL ON FUNCTION disputes.apply_appeal_reversal(
            uuid, text, uuid, timestamptz
        ) FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION disputes.get_attempt_for_dispute(uuid, uuid) TO api, worker;
        GRANT EXECUTE ON FUNCTION disputes.is_case_party(uuid, uuid) TO api, worker;
        GRANT EXECUTE ON FUNCTION disputes.apply_appeal_reversal(
            uuid, text, uuid, timestamptz
        ) TO restricted_admin, worker;
        """
    )

    op.execute("GRANT USAGE ON SCHEMA disputes TO api, worker, restricted_admin")
    op.execute(
        "GRANT SELECT, INSERT, UPDATE, DELETE ON "
        "disputes.disputes, disputes.case_assignments, "
        "disputes.statements, disputes.case_decisions "
        "TO api, worker, restricted_admin"
    )

    for tbl in ("disputes", "case_assignments", "statements", "case_decisions"):
        op.execute(f"ALTER TABLE disputes.{tbl} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE disputes.{tbl} FORCE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY disputes_{tbl}_worker ON disputes.{tbl} "
            "FOR ALL USING (current_setting('rise.scope', true) LIKE 'worker:%') "
            "WITH CHECK (current_setting('rise.scope', true) LIKE 'worker:%')"
        )
        op.execute(
            f"CREATE POLICY disputes_{tbl}_admin ON disputes.{tbl} "
            "FOR ALL TO restricted_admin USING (true) WITH CHECK (true)"
        )

    op.execute(
        "CREATE POLICY disputes_party_all ON disputes.disputes FOR ALL "
        "USING (participant_id = NULLIF(current_setting('rise.actor', true), '')::uuid "
        "OR reviewer_id = NULLIF(current_setting('rise.actor', true), '')::uuid) "
        "WITH CHECK (participant_id = NULLIF(current_setting('rise.actor', true), '')::uuid "
        "OR reviewer_id = NULLIF(current_setting('rise.actor', true), '')::uuid)"
    )
    op.execute(
        "CREATE POLICY statements_party_all ON disputes.statements FOR ALL "
        "USING (disputes.is_case_party("
        "case_id, NULLIF(current_setting('rise.actor', true), '')::uuid)) "
        "WITH CHECK (party_id = NULLIF(current_setting('rise.actor', true), '')::uuid)"
    )
    op.execute(
        "CREATE POLICY case_decisions_party_read ON disputes.case_decisions FOR SELECT "
        "USING (disputes.is_case_party("
        "case_id, NULLIF(current_setting('rise.actor', true), '')::uuid))"
    )


def downgrade() -> None:
    for tbl in ("case_decisions", "statements", "case_assignments", "disputes"):
        op.drop_table(tbl, schema="disputes")
    op.execute(
        "DROP FUNCTION IF EXISTS disputes.apply_appeal_reversal(uuid, text, uuid, timestamptz)"
    )
    op.execute("DROP FUNCTION IF EXISTS disputes.is_case_party(uuid, uuid)")
    op.execute("DROP FUNCTION IF EXISTS disputes.get_attempt_for_dispute(uuid, uuid)")
    op.execute("DROP SCHEMA IF EXISTS disputes CASCADE")
