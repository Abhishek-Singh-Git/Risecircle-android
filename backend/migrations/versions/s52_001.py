"""S52 challenges.log_evidence with FORCE RLS and single-use log constraint."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "s52_001"
down_revision = "s51_001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "log_evidence",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "attempt_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("challenges.challenge_attempts.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "owner_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("identity.principals.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "log_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("activity.activity_logs.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("log_version", sa.BigInteger(), nullable=False),
        sa.Column("local_date", sa.Date(), nullable=False),
        sa.Column("amount", sa.Integer(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column("released_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("status IN ('consumed', 'released')", name="ck_log_evidence_status"),
        schema="challenges",
    )
    op.create_index(
        "uq_log_evidence_live_log",
        "log_evidence",
        ["log_id"],
        unique=True,
        postgresql_where=sa.text("status = 'consumed'"),
        schema="challenges",
    )
    op.create_index(
        "ix_log_evidence_owner_date",
        "log_evidence",
        ["owner_id", "local_date"],
        schema="challenges",
    )

    op.execute(
        """
        CREATE FUNCTION challenges.fetch_eligible_goal_logs(
            p_owner uuid, p_goal uuid, p_unit text,
            p_decided timestamptz, p_deadline timestamptz, p_attempt uuid
        )
        RETURNS TABLE(id uuid, local_date date, amount integer, version bigint)
        LANGUAGE plpgsql
        STABLE
        SECURITY DEFINER
        SET search_path = pg_catalog, public
        AS $$
        DECLARE
            v_prev_actor text := COALESCE(current_setting('rise.actor', true), '');
        BEGIN
            PERFORM set_config('rise.actor', p_owner::text, true);
            IF NOT EXISTS (
                SELECT 1 FROM goals.goals g
                WHERE g.id = p_goal
                  AND g.owner_id = p_owner
                  AND g.unit = p_unit
                  AND g.deleted_at IS NULL
            ) THEN
                PERFORM set_config('rise.actor', v_prev_actor, true);
                RETURN;
            END IF;
            RETURN QUERY
            SELECT l.id, l.local_date, l.amount, l.version
            FROM activity.activity_logs l
            WHERE l.owner_id = p_owner
              AND l.goal_id = p_goal
              AND l.deleted_at IS NULL
              AND l.logged_at >= p_decided
              AND l.logged_at <= p_deadline
              AND NOT EXISTS (
                  SELECT 1 FROM challenges.log_evidence le
                  WHERE le.log_id = l.id
                    AND le.status = 'consumed'
                    AND le.attempt_id <> p_attempt
              )
            ORDER BY l.local_date ASC, l.logged_at ASC, l.id ASC;
            PERFORM set_config('rise.actor', v_prev_actor, true);
        END;
        $$;

        REVOKE ALL ON FUNCTION challenges.fetch_eligible_goal_logs(
            uuid, uuid, text, timestamptz, timestamptz, uuid
        ) FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION challenges.fetch_eligible_goal_logs(
            uuid, uuid, text, timestamptz, timestamptz, uuid
        ) TO worker;
        """
    )

    op.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON challenges.log_evidence TO api, worker")
    op.execute("ALTER TABLE challenges.log_evidence ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE challenges.log_evidence FORCE ROW LEVEL SECURITY")
    op.execute(
        "CREATE POLICY log_evidence_worker ON challenges.log_evidence "
        "FOR ALL USING (current_setting('rise.scope', true) LIKE 'worker:%') "
        "WITH CHECK (current_setting('rise.scope', true) LIKE 'worker:%')"
    )
    op.execute(
        "CREATE POLICY log_evidence_owner_read ON challenges.log_evidence FOR SELECT "
        "USING (owner_id = NULLIF(current_setting('rise.actor', true), '')::uuid)"
    )


def downgrade() -> None:
    op.drop_table("log_evidence", schema="challenges")
    op.execute(
        "DROP FUNCTION IF EXISTS challenges.fetch_eligible_goal_logs("
        "uuid, uuid, text, timestamptz, timestamptz, uuid)"
    )
