"""S48 challenges.submissions and media.consume_ready_asset with FORCE RLS."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "s48_001"
down_revision = "s47_001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "submissions",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "attempt_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("challenges.challenge_attempts.id", ondelete="CASCADE"),
            nullable=False,
            unique=True,
        ),
        sa.Column(
            "asset_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("media.media_assets.id", ondelete="RESTRICT"),
            nullable=False,
            unique=True,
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
        sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("review_due_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "review_due_at = submitted_at + interval '12 hours'",
            name="ck_submissions_12h_due",
        ),
        schema="challenges",
    )
    op.create_index(
        "ix_submissions_waiting_due",
        "submissions",
        ["review_due_at"],
        postgresql_where=sa.text("resolved_at IS NULL"),
        schema="challenges",
    )

    op.execute(
        """
        CREATE FUNCTION media.consume_ready_asset(
            p_asset uuid, p_owner uuid, p_attempt uuid, p_now timestamptz
        )
        RETURNS boolean
        LANGUAGE plpgsql
        SECURITY DEFINER
        SET search_path = pg_catalog, public
        AS $$
        DECLARE
            v_prev text := COALESCE(current_setting('rise.scope', true), '');
            v_id uuid;
        BEGIN
            PERFORM set_config('rise.scope', 'worker:media', true);
            UPDATE media.media_assets
            SET attached_at = p_now
            WHERE id = p_asset
              AND owner_id = p_owner
              AND attempt_id = p_attempt
              AND attached_at IS NULL
              AND expires_at > p_now
            RETURNING id INTO v_id;
            PERFORM set_config('rise.scope', v_prev, true);
            RETURN v_id IS NOT NULL;
        END;
        $$;

        REVOKE ALL ON FUNCTION media.consume_ready_asset(uuid, uuid, uuid, timestamptz) FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION media.consume_ready_asset(
            uuid, uuid, uuid, timestamptz
        ) TO api, worker;
        """
    )

    op.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON challenges.submissions TO api, worker")
    op.execute("ALTER TABLE challenges.submissions ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE challenges.submissions FORCE ROW LEVEL SECURITY")
    op.execute(
        "CREATE POLICY submissions_worker ON challenges.submissions "
        "FOR ALL USING (current_setting('rise.scope', true) LIKE 'worker:%') "
        "WITH CHECK (current_setting('rise.scope', true) LIKE 'worker:%')"
    )
    op.execute(
        "CREATE POLICY submissions_party_read ON challenges.submissions FOR SELECT "
        "USING (participant_id = NULLIF(current_setting('rise.actor', true), '')::uuid "
        "OR reviewer_id = NULLIF(current_setting('rise.actor', true), '')::uuid)"
    )
    op.execute(
        "CREATE POLICY submissions_participant_insert ON challenges.submissions FOR INSERT "
        "WITH CHECK (participant_id = NULLIF(current_setting('rise.actor', true), '')::uuid)"
    )


def downgrade() -> None:
    op.drop_table("submissions", schema="challenges")
    op.execute("DROP FUNCTION IF EXISTS media.consume_ready_asset(uuid, uuid, uuid, timestamptz)")
