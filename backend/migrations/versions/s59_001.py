"""S59 consenting pairs and teams: teams, week_rosters, invites, members, standings."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "s59_001"
down_revision = "s58_001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "teams",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "circle_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("circles.circles.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("format", sa.Text(), nullable=False),
        sa.Column("name", sa.Text(), nullable=True),
        sa.Column(
            "created_by",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("identity.principals.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.CheckConstraint("format IN ('pair', 'team')", name="ck_teams_format"),
        schema="competition",
    )

    op.create_table(
        "week_rosters",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "team_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("competition.teams.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "circle_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("circles.circles.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("week_start", sa.Date(), nullable=False),
        sa.Column("format", sa.Text(), nullable=False),
        sa.Column("target_size", sa.Integer(), nullable=False),
        sa.Column("locked_denominator", sa.Integer(), nullable=True),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("locked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.UniqueConstraint("team_id", "week_start", name="uq_week_rosters_team_week"),
        sa.CheckConstraint("format IN ('pair', 'team')", name="ck_week_rosters_format"),
        sa.CheckConstraint(
            "(format = 'pair' AND target_size = 2) OR "
            "(format = 'team' AND target_size BETWEEN 3 AND 10)",
            name="ck_week_rosters_target_size",
        ),
        sa.CheckConstraint(
            "locked_denominator IS NULL OR locked_denominator >= 2",
            name="ck_week_rosters_locked_denom",
        ),
        sa.CheckConstraint(
            "status IN ('forming', 'eligible', 'ineligible', 'locked')",
            name="ck_week_rosters_status",
        ),
        schema="competition",
    )

    op.create_table(
        "team_invites",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "roster_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("competition.week_rosters.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "circle_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("circles.circles.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("week_start", sa.Date(), nullable=False),
        sa.Column(
            "inviter_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("identity.principals.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "invitee_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("identity.principals.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.UniqueConstraint("roster_id", "invitee_id", name="uq_team_invites_roster_invitee"),
        sa.CheckConstraint(
            "status IN ('pending', 'accepted', 'declined', 'expired', 'withdrawn')",
            name="ck_team_invites_status",
        ),
        schema="competition",
    )

    op.create_table(
        "roster_members",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "roster_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("competition.week_rosters.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "circle_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("circles.circles.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("week_start", sa.Date(), nullable=False),
        sa.Column(
            "principal_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("identity.principals.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("state", sa.Text(), nullable=False),
        sa.Column(
            "joined_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column("withdrawn_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint("circle_id", "week_start", "principal_id", name="uq_roster_mem_cw"),
        sa.CheckConstraint("state IN ('active', 'withdrawn')", name="ck_roster_members_state"),
        schema="competition",
    )

    op.create_table(
        "team_standings",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "week_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("competition.competition_weeks.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "circle_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("circles.circles.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "roster_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("competition.week_rosters.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("format", sa.Text(), nullable=False),
        sa.Column("revision", sa.BigInteger(), nullable=False),
        sa.Column("numerator", sa.BigInteger(), nullable=False),
        sa.Column("denominator", sa.Integer(), nullable=False),
        sa.Column("display_score", sa.Float(), nullable=False),
        sa.Column("rank", sa.Integer(), nullable=False),
        sa.Column("provisional", sa.Boolean(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.UniqueConstraint("week_id", "roster_id", "revision", name="uq_team_standings_rev"),
        sa.CheckConstraint("format IN ('pair', 'team')", name="ck_team_standings_format"),
        sa.CheckConstraint("numerator >= 0", name="ck_team_standings_num"),
        sa.CheckConstraint("denominator >= 2", name="ck_team_standings_den"),
        sa.CheckConstraint("rank >= 1", name="ck_team_standings_rank"),
        schema="competition",
    )
    op.create_index(
        "ix_team_standings_board",
        "team_standings",
        ["week_id", "format", "revision", "rank", "roster_id"],
        schema="competition",
    )

    op.execute(
        """
        CREATE FUNCTION competition.fetch_roster_member_scores(
            p_roster uuid, p_circle uuid, p_ws date, p_we date
        )
        RETURNS TABLE(active_count bigint, total_score bigint)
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
            SELECT
                COUNT(DISTINCT rm.principal_id)::bigint AS active_count,
                COALESCE(SUM(md.total_points), 0)::bigint AS total_score
            FROM competition.roster_members rm
            LEFT JOIN competition.member_days md
              ON md.circle_id = rm.circle_id
             AND md.principal_id = rm.principal_id
             AND md.local_date BETWEEN p_ws AND p_we
            WHERE rm.roster_id = p_roster
              AND rm.circle_id = p_circle
              AND rm.state = 'active';
            PERFORM set_config('rise.scope', v_prev, true);
        END;
        $$;

        REVOKE ALL ON FUNCTION competition.fetch_roster_member_scores(
            uuid, uuid, date, date
        ) FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION competition.fetch_roster_member_scores(
            uuid, uuid, date, date
        ) TO worker;
        """
    )

    op.execute(
        "GRANT SELECT, INSERT, UPDATE, DELETE ON "
        "competition.teams, competition.week_rosters, competition.team_invites, "
        "competition.roster_members, competition.team_standings "
        "TO api, worker"
    )
    for tbl in ("teams", "week_rosters", "team_invites", "roster_members", "team_standings"):
        op.execute(f"ALTER TABLE competition.{tbl} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE competition.{tbl} FORCE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY comp_{tbl}_worker ON competition.{tbl} "
            "FOR ALL USING (current_setting('rise.scope', true) LIKE 'worker:%') "
            "WITH CHECK (current_setting('rise.scope', true) LIKE 'worker:%')"
        )

    for tbl in ("teams", "week_rosters"):
        op.execute(
            f"CREATE POLICY comp_{tbl}_member_read ON competition.{tbl} FOR SELECT "
            "USING (challenges.is_circle_member("
            "circle_id, NULLIF(current_setting('rise.actor', true), '')::uuid))"
        )
        op.execute(
            f"CREATE POLICY comp_{tbl}_member_write ON competition.{tbl} FOR INSERT "
            "WITH CHECK (challenges.is_circle_member("
            "circle_id, NULLIF(current_setting('rise.actor', true), '')::uuid))"
        )
        op.execute(
            f"CREATE POLICY comp_{tbl}_member_upd ON competition.{tbl} FOR UPDATE "
            "USING (challenges.is_circle_member("
            "circle_id, NULLIF(current_setting('rise.actor', true), '')::uuid)) "
            "WITH CHECK (challenges.is_circle_member("
            "circle_id, NULLIF(current_setting('rise.actor', true), '')::uuid))"
        )

    op.execute(
        "CREATE POLICY comp_team_standings_member_read ON competition.team_standings FOR SELECT "
        "USING (challenges.is_circle_member("
        "circle_id, NULLIF(current_setting('rise.actor', true), '')::uuid))"
    )
    op.execute(
        "CREATE POLICY comp_roster_members_read ON competition.roster_members FOR SELECT "
        "USING (challenges.is_circle_member("
        "circle_id, NULLIF(current_setting('rise.actor', true), '')::uuid))"
    )
    op.execute(
        "CREATE POLICY comp_roster_members_write ON competition.roster_members FOR INSERT "
        "WITH CHECK (principal_id = NULLIF(current_setting('rise.actor', true), '')::uuid "
        "AND challenges.is_circle_member(circle_id, principal_id))"
    )
    op.execute(
        "CREATE POLICY comp_roster_members_upd ON competition.roster_members FOR UPDATE "
        "USING (principal_id = NULLIF(current_setting('rise.actor', true), '')::uuid "
        "AND challenges.is_circle_member(circle_id, principal_id)) "
        "WITH CHECK (principal_id = NULLIF(current_setting('rise.actor', true), '')::uuid)"
    )

    op.execute(
        "CREATE POLICY comp_team_invites_read ON competition.team_invites FOR SELECT "
        "USING (inviter_id = NULLIF(current_setting('rise.actor', true), '')::uuid "
        "OR invitee_id = NULLIF(current_setting('rise.actor', true), '')::uuid)"
    )
    op.execute(
        "CREATE POLICY comp_team_invites_insert ON competition.team_invites FOR INSERT "
        "WITH CHECK (inviter_id = NULLIF(current_setting('rise.actor', true), '')::uuid "
        "AND challenges.is_circle_member(circle_id, inviter_id))"
    )
    op.execute(
        "CREATE POLICY comp_team_invites_upd ON competition.team_invites FOR UPDATE "
        "USING (invitee_id = NULLIF(current_setting('rise.actor', true), '')::uuid "
        "OR inviter_id = NULLIF(current_setting('rise.actor', true), '')::uuid) "
        "WITH CHECK (invitee_id = NULLIF(current_setting('rise.actor', true), '')::uuid "
        "OR inviter_id = NULLIF(current_setting('rise.actor', true), '')::uuid)"
    )


def downgrade() -> None:
    for tbl in ("team_standings", "roster_members", "team_invites", "week_rosters", "teams"):
        op.drop_table(tbl, schema="competition")
    op.execute(
        "DROP FUNCTION IF EXISTS competition.fetch_roster_member_scores(uuid, uuid, date, date)"
    )
