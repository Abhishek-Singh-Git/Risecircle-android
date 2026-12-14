"""S58 competition_weeks, week_members, and standings with dense ranks and FORCE RLS."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "s58_001"
down_revision = "s57_001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "competition_weeks",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "circle_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("circles.circles.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("week_start", sa.Date(), nullable=False),
        sa.Column("week_key", sa.Text(), nullable=False),
        sa.Column("revision", sa.BigInteger(), nullable=False, server_default="1"),
        sa.Column("provisional", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint("circle_id", "week_start", name="uq_comp_weeks_circle_start"),
        schema="competition",
    )

    op.create_table(
        "week_members",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "week_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("competition.competition_weeks.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "principal_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("identity.principals.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("zone", sa.Text(), nullable=False),
        sa.Column("joined_local_date", sa.Date(), nullable=False),
        sa.UniqueConstraint("week_id", "principal_id", name="uq_week_members_week_pid"),
        schema="competition",
    )

    op.create_table(
        "standings",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "week_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("competition.competition_weeks.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "principal_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("identity.principals.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("revision", sa.BigInteger(), nullable=False),
        sa.Column("score", sa.Integer(), nullable=False),
        sa.Column("rank", sa.Integer(), nullable=False),
        sa.Column("provisional", sa.Boolean(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.UniqueConstraint("week_id", "principal_id", "revision", name="uq_standings_rev"),
        sa.CheckConstraint("score BETWEEN 0 AND 420", name="ck_standings_score"),
        sa.CheckConstraint("rank >= 1", name="ck_standings_rank"),
        schema="competition",
    )
    op.create_index(
        "ix_standings_board",
        "standings",
        ["week_id", "revision", "score", "principal_id"],
        schema="competition",
    )

    op.execute(
        """
        CREATE FUNCTION competition.fetch_week_member_scores(
            p_circle uuid, p_ws date, p_we date
        )
        RETURNS TABLE(principal_id uuid, score bigint)
        LANGUAGE plpgsql
        STABLE
        SECURITY DEFINER
        SET search_path = pg_catalog, public
        AS $$
        DECLARE
            v_prev text := COALESCE(current_setting('rise.scope', true), '');
        BEGIN
            PERFORM set_config('rise.scope', 'worker:competition', true);
            RETURN QUERY
            SELECT mp.principal_id, COALESCE(SUM(md.total_points), 0)::bigint AS score
            FROM circles.membership_periods mp
            LEFT JOIN competition.member_days md
              ON md.circle_id = mp.circle_id
             AND md.principal_id = mp.principal_id
             AND md.local_date BETWEEN p_ws AND p_we
            WHERE mp.circle_id = p_circle AND mp.ended_at IS NULL
            GROUP BY mp.principal_id
            ORDER BY score DESC, mp.principal_id ASC;
            PERFORM set_config('rise.scope', v_prev, true);
        END;
        $$;

        REVOKE ALL ON FUNCTION competition.fetch_week_member_scores(uuid, date, date) FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION competition.fetch_week_member_scores(
            uuid, date, date
        ) TO worker;
        """
    )

    op.execute(
        "GRANT SELECT, INSERT, UPDATE, DELETE ON "
        "competition.competition_weeks, competition.week_members, competition.standings "
        "TO api, worker"
    )
    for tbl in ("competition_weeks", "week_members", "standings"):
        op.execute(f"ALTER TABLE competition.{tbl} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE competition.{tbl} FORCE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY comp_{tbl}_worker ON competition.{tbl} "
            "FOR ALL USING (current_setting('rise.scope', true) LIKE 'worker:%') "
            "WITH CHECK (current_setting('rise.scope', true) LIKE 'worker:%')"
        )

    op.execute(
        "CREATE POLICY comp_weeks_member_read ON competition.competition_weeks FOR SELECT "
        "USING (challenges.is_circle_member("
        "circle_id, NULLIF(current_setting('rise.actor', true), '')::uuid))"
    )
    op.execute(
        "CREATE POLICY comp_standings_member_read ON competition.standings FOR SELECT "
        "USING (EXISTS (SELECT 1 FROM competition.competition_weeks w "
        "WHERE w.id = week_id AND challenges.is_circle_member("
        "w.circle_id, NULLIF(current_setting('rise.actor', true), '')::uuid)))"
    )


def downgrade() -> None:
    for tbl in ("standings", "week_members", "competition_weeks"):
        op.drop_table(tbl, schema="competition")
    op.execute("DROP FUNCTION IF EXISTS competition.fetch_week_member_scores(uuid, date, date)")
