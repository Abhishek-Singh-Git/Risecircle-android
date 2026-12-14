"""S62 shared rituals schema: rituals, ritual_members, occurrences, checkins."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "s62_001"
down_revision = "s59_001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("CREATE SCHEMA IF NOT EXISTS rituals")
    op.execute("GRANT USAGE ON SCHEMA rituals TO api, worker")

    op.create_table(
        "rituals",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "circle_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("circles.circles.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "organizer_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("identity.principals.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("preset_kind", sa.Text(), nullable=True),
        sa.Column("organizer_zone", sa.Text(), nullable=False),
        sa.Column("duration_minutes", sa.Integer(), nullable=False),
        sa.Column("recurrence", sa.Text(), nullable=False),
        sa.Column("occurrence_count", sa.Integer(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column("canceled_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("char_length(title) BETWEEN 1 AND 80", name="ck_rituals_title"),
        sa.CheckConstraint("duration_minutes BETWEEN 5 AND 240", name="ck_rituals_duration"),
        sa.CheckConstraint("recurrence IN ('once', 'weekly')", name="ck_rituals_recurrence"),
        sa.CheckConstraint("occurrence_count BETWEEN 1 AND 8", name="ck_rituals_occ_count"),
        sa.CheckConstraint(
            "status IN ('active', 'canceled', 'completed')",
            name="ck_rituals_status",
        ),
        schema="rituals",
    )

    op.create_table(
        "ritual_members",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "ritual_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("rituals.rituals.id", ondelete="CASCADE"),
            nullable=False,
        ),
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
        sa.Column("role", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint("ritual_id", "principal_id", name="uq_ritual_members_rp"),
        sa.CheckConstraint("role IN ('organizer', 'participant')", name="ck_ritual_members_role"),
        sa.CheckConstraint(
            "status IN ('invited', 'accepted', 'declined', 'withdrawn')",
            name="ck_ritual_members_status",
        ),
        schema="rituals",
    )

    op.create_table(
        "occurrences",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "ritual_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("rituals.rituals.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "circle_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("circles.circles.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("seq", sa.Integer(), nullable=False),
        sa.Column("starts_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ends_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.UniqueConstraint("ritual_id", "starts_at", name="uq_ritual_occ_series_start"),
        sa.CheckConstraint("seq >= 1", name="ck_ritual_occ_seq"),
        sa.CheckConstraint("ends_at > starts_at", name="ck_ritual_occ_window"),
        sa.CheckConstraint(
            "status IN ('scheduled', 'canceled', 'completed')",
            name="ck_ritual_occ_status",
        ),
        schema="rituals",
    )
    op.create_index(
        "ix_ritual_occ_due",
        "occurrences",
        ["status", "starts_at"],
        schema="rituals",
    )

    op.create_table(
        "checkins",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "occurrence_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("rituals.occurrences.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "ritual_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("rituals.rituals.id", ondelete="CASCADE"),
            nullable=False,
        ),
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
        sa.Column(
            "checked_in_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.UniqueConstraint("occurrence_id", "principal_id", name="uq_ritual_checkins_om"),
        schema="rituals",
    )

    op.execute(
        "GRANT SELECT, INSERT, UPDATE, DELETE ON "
        "rituals.rituals, rituals.ritual_members, rituals.occurrences, rituals.checkins "
        "TO api, worker"
    )
    for tbl in ("rituals", "ritual_members", "occurrences", "checkins"):
        op.execute(f"ALTER TABLE rituals.{tbl} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE rituals.{tbl} FORCE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY rituals_{tbl}_worker ON rituals.{tbl} "
            "FOR ALL USING (current_setting('rise.scope', true) LIKE 'worker:%') "
            "WITH CHECK (current_setting('rise.scope', true) LIKE 'worker:%')"
        )
        op.execute(
            f"CREATE POLICY rituals_{tbl}_member_read ON rituals.{tbl} FOR SELECT "
            "USING (challenges.is_circle_member("
            "circle_id, NULLIF(current_setting('rise.actor', true), '')::uuid))"
        )

    op.execute(
        "CREATE POLICY rituals_rituals_org_write ON rituals.rituals FOR INSERT "
        "WITH CHECK (organizer_id = NULLIF(current_setting('rise.actor', true), '')::uuid "
        "AND challenges.is_circle_member(circle_id, organizer_id))"
    )
    op.execute(
        "CREATE POLICY rituals_rituals_org_upd ON rituals.rituals FOR UPDATE "
        "USING (organizer_id = NULLIF(current_setting('rise.actor', true), '')::uuid) "
        "WITH CHECK (organizer_id = NULLIF(current_setting('rise.actor', true), '')::uuid)"
    )
    op.execute(
        "CREATE POLICY rituals_members_write ON rituals.ritual_members FOR INSERT "
        "WITH CHECK (challenges.is_circle_member("
        "circle_id, NULLIF(current_setting('rise.actor', true), '')::uuid))"
    )
    op.execute(
        "CREATE POLICY rituals_members_upd ON rituals.ritual_members FOR UPDATE "
        "USING (principal_id = NULLIF(current_setting('rise.actor', true), '')::uuid) "
        "WITH CHECK (principal_id = NULLIF(current_setting('rise.actor', true), '')::uuid)"
    )
    op.execute(
        "CREATE POLICY rituals_occ_write ON rituals.occurrences FOR INSERT "
        "WITH CHECK (challenges.is_circle_member("
        "circle_id, NULLIF(current_setting('rise.actor', true), '')::uuid))"
    )
    op.execute(
        "CREATE POLICY rituals_occ_upd ON rituals.occurrences FOR UPDATE "
        "USING (challenges.is_circle_member("
        "circle_id, NULLIF(current_setting('rise.actor', true), '')::uuid)) "
        "WITH CHECK (challenges.is_circle_member("
        "circle_id, NULLIF(current_setting('rise.actor', true), '')::uuid))"
    )
    op.execute(
        "CREATE POLICY rituals_checkins_write ON rituals.checkins FOR INSERT "
        "WITH CHECK (principal_id = NULLIF(current_setting('rise.actor', true), '')::uuid "
        "AND challenges.is_circle_member(circle_id, principal_id))"
    )

    op.execute(
        """
        CREATE FUNCTION rituals.cancel_future(p_ritual uuid, p_ts timestamptz)
        RETURNS void
        LANGUAGE plpgsql
        SECURITY DEFINER
        SET search_path = pg_catalog, public
        AS $$
        DECLARE
            v_prev text := COALESCE(current_setting('rise.scope', true), '');
        BEGIN
            PERFORM set_config('rise.scope', 'worker:rituals', true);
            UPDATE rituals.rituals SET status = 'canceled', canceled_at = p_ts
            WHERE id = p_ritual AND status = 'active';
            UPDATE rituals.occurrences SET status = 'canceled'
            WHERE ritual_id = p_ritual AND status = 'scheduled' AND ends_at > p_ts;
            PERFORM set_config('rise.scope', v_prev, true);
        END;
        $$;

        REVOKE ALL ON FUNCTION rituals.cancel_future(uuid, timestamptz) FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION rituals.cancel_future(uuid, timestamptz) TO api, worker;
        """
    )


def downgrade() -> None:
    op.execute("DROP FUNCTION IF EXISTS rituals.cancel_future(uuid, timestamptz)")
    for tbl in ("checkins", "occurrences", "ritual_members", "rituals"):
        op.drop_table(tbl, schema="rituals")
    op.execute("DROP SCHEMA IF EXISTS rituals")
