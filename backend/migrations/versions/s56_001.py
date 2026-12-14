"""S56 competition best-three wins, credit_entries, xp_balances, and badge_grants with FORCE RLS."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "s56_001"
down_revision = "s54_001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("CREATE SCHEMA IF NOT EXISTS competition")

    op.create_table(
        "member_days",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "circle_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("circles.circles.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "principal_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("identity.principals.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("local_date", sa.Date(), nullable=False),
        sa.Column("win_points", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("revision", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.UniqueConstraint("circle_id", "principal_id", "local_date", name="uq_member_days_key"),
        sa.CheckConstraint("win_points BETWEEN 0 AND 30", name="ck_member_days_win_points"),
        schema="competition",
    )

    op.create_table(
        "counted_attempts",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "member_day_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("competition.member_days.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("slot", sa.Integer(), nullable=False),
        sa.Column(
            "attempt_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("challenges.challenge_attempts.id", ondelete="CASCADE"),
            nullable=False,
            unique=True,
        ),
        sa.Column("outcome", sa.Text(), nullable=False),
        sa.Column("points", sa.Integer(), nullable=False),
        sa.UniqueConstraint("member_day_id", "slot", name="uq_counted_attempts_day_slot"),
        sa.CheckConstraint("slot BETWEEN 1 AND 3", name="ck_counted_attempts_slot"),
        sa.CheckConstraint("outcome IN ('passed', 'unreviewed_pass')", name="ck_counted_outcome"),
        sa.CheckConstraint("points IN (5, 10)", name="ck_counted_points"),
        schema="competition",
    )

    op.create_table(
        "credit_entries",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("source_revision", sa.BigInteger(), nullable=False),
        sa.Column(
            "member_day_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("competition.member_days.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("component", sa.Text(), nullable=False),
        sa.Column("adjustment_key", sa.Text(), nullable=False),
        sa.Column("delta", sa.Integer(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.UniqueConstraint(
            "source_revision",
            "member_day_id",
            "component",
            "adjustment_key",
            name="uq_credit_entries_idemp",
        ),
        sa.CheckConstraint("component IN ('win_points', 'xp')", name="ck_credit_component"),
        schema="competition",
    )

    op.create_table(
        "xp_balances",
        sa.Column(
            "principal_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("identity.principals.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("xp_total", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("verified_win_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.CheckConstraint("xp_total >= 0", name="ck_xp_balances_nonneg"),
        sa.CheckConstraint("verified_win_count >= 0", name="ck_xp_verified_nonneg"),
        schema="competition",
    )

    op.create_table(
        "badge_grants",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "principal_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("identity.principals.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("badge_code", sa.Text(), nullable=False),
        sa.Column(
            "granted_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint("principal_id", "badge_code", name="uq_badge_grants_principal_code"),
        sa.CheckConstraint(
            "badge_code IN ('first_verified_win', 'tenth_verified_win')",
            name="ck_badge_code",
        ),
        schema="competition",
    )

    op.execute(
        """
        CREATE FUNCTION competition.fetch_day_eligible_passes(
            p_circle uuid, p_principal uuid, p_local_date date
        )
        RETURNS TABLE(attempt_id uuid, outcome text, resolved_at timestamptz)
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
            SELECT a.id, r.outcome, r.resolved_at
            FROM challenges.challenge_attempts a
            JOIN challenges.attempt_results r ON r.attempt_id = a.id
            WHERE a.circle_id = p_circle
              AND a.participant_id = p_principal
              AND r.outcome IN ('passed', 'unreviewed_pass')
              AND COALESCE(r.qualification_date, r.resolved_at::date) = p_local_date
            ORDER BY
                CASE WHEN r.outcome = 'passed' THEN 0 ELSE 1 END ASC,
                r.resolved_at ASC,
                a.id ASC;
            PERFORM set_config('rise.scope', v_prev, true);
        END;
        $$;

        REVOKE ALL ON FUNCTION competition.fetch_day_eligible_passes(uuid, uuid, date) FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION competition.fetch_day_eligible_passes(
            uuid, uuid, date
        ) TO worker;
        """
    )

    op.execute("GRANT USAGE ON SCHEMA competition TO api, worker")
    op.execute(
        "GRANT SELECT, INSERT, UPDATE, DELETE ON "
        "competition.member_days, competition.counted_attempts, "
        "competition.credit_entries, competition.xp_balances, competition.badge_grants "
        "TO api, worker"
    )
    for tbl in ("member_days", "counted_attempts", "credit_entries", "xp_balances", "badge_grants"):
        op.execute(f"ALTER TABLE competition.{tbl} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE competition.{tbl} FORCE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY comp_{tbl}_worker ON competition.{tbl} "
            "FOR ALL USING (current_setting('rise.scope', true) LIKE 'worker:%') "
            "WITH CHECK (current_setting('rise.scope', true) LIKE 'worker:%')"
        )

    for tbl in ("member_days", "xp_balances", "badge_grants"):
        op.execute(
            f"CREATE POLICY comp_{tbl}_self_read ON competition.{tbl} FOR SELECT "
            "USING (principal_id = NULLIF(current_setting('rise.actor', true), '')::uuid)"
        )


def downgrade() -> None:
    for tbl in ("badge_grants", "xp_balances", "credit_entries", "counted_attempts", "member_days"):
        op.drop_table(tbl, schema="competition")
    op.execute("DROP FUNCTION IF EXISTS competition.fetch_day_eligible_passes(uuid, uuid, date)")
    op.execute("DROP SCHEMA IF EXISTS competition CASCADE")
