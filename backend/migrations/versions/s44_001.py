"""S44 challenges, challenge_attempts, and attempt_history with FORCE RLS."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "s44_001"
down_revision = "s40_001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("CREATE SCHEMA IF NOT EXISTS challenges")

    op.create_table(
        "challenges",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "circle_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("circles.circles.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "creator_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("identity.principals.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("conditions", sa.Text(), nullable=False),
        sa.Column("stakes_text", sa.Text(), nullable=True),
        sa.Column("deadline", sa.DateTime(timezone=True), nullable=False),
        sa.Column("mode", sa.Text(), nullable=False),
        sa.Column("log_rule", postgresql.JSONB(), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.CheckConstraint("char_length(conditions) BETWEEN 1 AND 500", name="ck_challenges_cond"),
        sa.CheckConstraint(
            "stakes_text IS NULL OR char_length(stakes_text) <= 140",
            name="ck_challenges_stakes_len",
        ),
        sa.CheckConstraint("mode IN ('log_rule', 'manual_proof')", name="ck_challenges_mode"),
        sa.CheckConstraint(
            "(mode = 'log_rule' AND log_rule IS NOT NULL) OR "
            "(mode = 'manual_proof' AND log_rule IS NULL)",
            name="ck_challenges_mode_rule",
        ),
        schema="challenges",
    )
    op.create_index(
        "ix_challenges_reviewer", "challenges", ["creator_id", "deadline"], schema="challenges"
    )

    op.create_table(
        "challenge_attempts",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "challenge_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("challenges.challenges.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "circle_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("circles.circles.id", ondelete="CASCADE"),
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
        sa.Column("mode", sa.Text(), nullable=False),
        sa.Column("state", sa.Text(), nullable=False, server_default="invited"),
        sa.Column("version", sa.BigInteger(), nullable=False, server_default="1"),
        sa.Column(
            "bound_goal_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("goals.goals.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("locked_unit", sa.Text(), nullable=True),
        sa.Column("locked_target_amount", sa.Integer(), nullable=True),
        sa.Column("deadline", sa.DateTime(timezone=True), nullable=False),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("settled_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.UniqueConstraint(
            "challenge_id", "participant_id", name="uq_attempts_challenge_participant"
        ),
        sa.CheckConstraint("participant_id <> reviewer_id", name="ck_attempts_no_self_review"),
        sa.CheckConstraint(
            "state IN ("
            "'invited', 'accepted', 'declined', 'submitted', 'waiting_review', "
            "'passed', 'unreviewed_pass', 'failed', 'expired', 'voided'"
            ")",
            name="ck_attempts_state",
        ),
        sa.CheckConstraint(
            "bound_goal_id IS NULL OR mode = 'log_rule'", name="ck_attempts_goal_mode"
        ),
        schema="challenges",
    )
    op.create_index(
        "ix_attempts_participant_state_dl",
        "challenge_attempts",
        ["participant_id", "state", "deadline"],
        schema="challenges",
    )
    op.create_index(
        "ix_attempts_reviewer_state",
        "challenge_attempts",
        ["reviewer_id", "state"],
        schema="challenges",
    )

    op.create_table(
        "attempt_history",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "attempt_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("challenges.challenge_attempts.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("version", sa.BigInteger(), nullable=False),
        sa.Column("from_state", sa.Text(), nullable=False),
        sa.Column("to_state", sa.Text(), nullable=False),
        sa.Column("event_name", sa.Text(), nullable=False),
        sa.Column("actor_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.UniqueConstraint("attempt_id", "version", name="uq_attempt_history_attempt_ver"),
        schema="challenges",
    )

    op.execute(
        """
        CREATE FUNCTION challenges.is_circle_member(p_circle uuid, p_principal uuid)
        RETURNS boolean
        LANGUAGE sql
        STABLE
        SECURITY DEFINER
        SET search_path = pg_catalog, public
        AS $$
            SELECT EXISTS (
                SELECT 1 FROM circles.membership_periods mp
                WHERE mp.circle_id = p_circle
                  AND mp.principal_id = p_principal
                  AND mp.ended_at IS NULL
            );
        $$;

        CREATE FUNCTION challenges.is_blocked_pair(p_a uuid, p_b uuid)
        RETURNS boolean
        LANGUAGE sql
        STABLE
        SECURITY DEFINER
        SET search_path = pg_catalog, public
        AS $$
            SELECT EXISTS (
                SELECT 1 FROM safety.user_blocks b
                WHERE (b.blocker_id = p_a AND b.blocked_id = p_b)
                   OR (b.blocker_id = p_b AND b.blocked_id = p_a)
            );
        $$;

        CREATE FUNCTION challenges.verify_owned_goal(p_goal uuid, p_owner uuid, p_unit text)
        RETURNS boolean
        LANGUAGE plpgsql
        SECURITY DEFINER
        SET search_path = pg_catalog, public
        AS $$
        DECLARE
            v_prev text := COALESCE(current_setting('rise.actor', true), '');
            v_ok boolean;
        BEGIN
            PERFORM set_config('rise.actor', p_owner::text, true);
            SELECT EXISTS (
                SELECT 1 FROM goals.goals g
                WHERE g.id = p_goal
                  AND g.owner_id = p_owner
                  AND g.unit = p_unit
                  AND g.deleted_at IS NULL
            ) INTO v_ok;
            PERFORM set_config('rise.actor', v_prev, true);
            RETURN v_ok;
        END;
        $$;

        CREATE FUNCTION challenges.can_view_challenge(p_challenge uuid, p_actor uuid)
        RETURNS boolean
        LANGUAGE sql
        STABLE
        SECURITY DEFINER
        SET search_path = pg_catalog, public
        AS $$
            SELECT EXISTS (
                SELECT 1 FROM challenges.challenge_attempts a
                WHERE a.challenge_id = p_challenge
                  AND (a.participant_id = p_actor OR a.reviewer_id = p_actor)
            );
        $$;

        REVOKE ALL ON FUNCTION challenges.is_circle_member(uuid, uuid) FROM PUBLIC;
        REVOKE ALL ON FUNCTION challenges.is_blocked_pair(uuid, uuid) FROM PUBLIC;
        REVOKE ALL ON FUNCTION challenges.verify_owned_goal(uuid, uuid, text) FROM PUBLIC;
        REVOKE ALL ON FUNCTION challenges.can_view_challenge(uuid, uuid) FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION challenges.is_circle_member(uuid, uuid) TO api, worker;
        GRANT EXECUTE ON FUNCTION challenges.is_blocked_pair(uuid, uuid) TO api, worker;
        GRANT EXECUTE ON FUNCTION challenges.verify_owned_goal(uuid, uuid, text) TO api, worker;
        GRANT EXECUTE ON FUNCTION challenges.can_view_challenge(uuid, uuid) TO api, worker;
        """
    )

    op.execute("GRANT USAGE ON SCHEMA challenges TO api, worker")
    op.execute(
        "GRANT SELECT, INSERT, UPDATE, DELETE ON "
        "challenges.challenges, challenges.challenge_attempts, challenges.attempt_history "
        "TO api, worker"
    )

    for tbl in ("challenges", "challenge_attempts", "attempt_history"):
        op.execute(f"ALTER TABLE challenges.{tbl} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE challenges.{tbl} FORCE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY challenges_{tbl}_worker ON challenges.{tbl} "
            "FOR ALL USING (current_setting('rise.scope', true) LIKE 'worker:%') "
            "WITH CHECK (current_setting('rise.scope', true) LIKE 'worker:%')"
        )

    op.execute(
        "CREATE POLICY challenges_creator_insert ON challenges.challenges FOR INSERT "
        "WITH CHECK (creator_id = NULLIF(current_setting('rise.actor', true), '')::uuid)"
    )
    op.execute(
        "CREATE POLICY challenges_party_read ON challenges.challenges FOR SELECT "
        "USING (creator_id = NULLIF(current_setting('rise.actor', true), '')::uuid "
        "OR challenges.can_view_challenge("
        "id, NULLIF(current_setting('rise.actor', true), '')::uuid))"
    )
    op.execute(
        "CREATE POLICY challenges_attempts_party_read ON challenges.challenge_attempts FOR SELECT "
        "USING (participant_id = NULLIF(current_setting('rise.actor', true), '')::uuid "
        "OR reviewer_id = NULLIF(current_setting('rise.actor', true), '')::uuid)"
    )
    op.execute(
        "CREATE POLICY challenges_attempts_reviewer_insert ON challenges.challenge_attempts "
        "FOR INSERT WITH CHECK ("
        "reviewer_id = NULLIF(current_setting('rise.actor', true), '')::uuid)"
    )
    op.execute(
        "CREATE POLICY challenges_attempts_participant_update ON challenges.challenge_attempts "
        "FOR UPDATE USING (participant_id = NULLIF(current_setting('rise.actor', true), '')::uuid) "
        "WITH CHECK (participant_id = NULLIF(current_setting('rise.actor', true), '')::uuid)"
    )
    op.execute(
        "CREATE POLICY challenges_history_api ON challenges.attempt_history FOR ALL "
        "USING (true) WITH CHECK (true)"
    )


def downgrade() -> None:
    for tbl in ("attempt_history", "challenge_attempts", "challenges"):
        op.drop_table(tbl, schema="challenges")
    op.execute("DROP SCHEMA IF EXISTS challenges CASCADE")
