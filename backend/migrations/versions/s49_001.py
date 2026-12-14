"""S49 media.view_grants and media.purge_receipts with FORCE RLS."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "s49_001"
down_revision = "s48_001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "view_grants",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("jti", postgresql.UUID(as_uuid=True), nullable=False, unique=True),
        sa.Column("sid", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "asset_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("media.media_assets.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "attempt_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("challenges.challenge_attempts.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "reviewer_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("identity.principals.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("opaque_token", sa.Text(), nullable=False, unique=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("claimed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("lease_end", sa.DateTime(timezone=True), nullable=True),
        sa.Column("confirmed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        schema="media",
    )
    op.create_index(
        "uq_view_grants_active_asset",
        "view_grants",
        ["asset_id"],
        unique=True,
        postgresql_where=sa.text("revoked_at IS NULL AND confirmed_at IS NULL"),
        schema="media",
    )

    op.create_table(
        "purge_receipts",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("asset_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("sanitized_key", sa.Text(), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.CheckConstraint(
            "reason IN ('confirmed', 'expired', 'lease_expired', 'revoked', 'resolved', 'aborted')",
            name="ck_purge_receipts_reason",
        ),
        schema="media",
    )

    op.execute(
        """
        CREATE FUNCTION media.get_review_asset(
            p_attempt uuid, p_reviewer uuid
        )
        RETURNS TABLE(asset_id uuid, sanitized_key text, mime_type text, review_due_at timestamptz)
        LANGUAGE plpgsql
        SECURITY DEFINER
        SET search_path = pg_catalog, public
        AS $$
        DECLARE
            v_prev text := COALESCE(current_setting('rise.scope', true), '');
        BEGIN
            PERFORM set_config('rise.scope', 'worker:media', true);
            RETURN QUERY
            SELECT a.id, a.sanitized_key, a.mime_type, s.review_due_at
            FROM challenges.submissions s
            JOIN media.media_assets a ON a.id = s.asset_id
            WHERE s.attempt_id = p_attempt
              AND s.reviewer_id = p_reviewer
              AND s.resolved_at IS NULL;
            PERFORM set_config('rise.scope', v_prev, true);
        END;
        $$;

        REVOKE ALL ON FUNCTION media.get_review_asset(uuid, uuid) FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION media.get_review_asset(uuid, uuid) TO api, worker;
        """
    )

    op.execute(
        "GRANT SELECT, INSERT, UPDATE, DELETE ON "
        "media.view_grants, media.purge_receipts TO api, worker"
    )
    for tbl in ("view_grants", "purge_receipts"):
        op.execute(f"ALTER TABLE media.{tbl} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE media.{tbl} FORCE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY media_{tbl}_worker ON media.{tbl} "
            "FOR ALL USING (current_setting('rise.scope', true) LIKE 'worker:%') "
            "WITH CHECK (current_setting('rise.scope', true) LIKE 'worker:%')"
        )

    op.execute(
        "CREATE POLICY view_grants_reviewer ON media.view_grants FOR ALL "
        "USING (reviewer_id = NULLIF(current_setting('rise.actor', true), '')::uuid) "
        "WITH CHECK (reviewer_id = NULLIF(current_setting('rise.actor', true), '')::uuid)"
    )
    op.execute(
        "CREATE POLICY purge_receipts_api_insert ON media.purge_receipts FOR INSERT "
        "WITH CHECK (true)"
    )


def downgrade() -> None:
    op.drop_table("purge_receipts", schema="media")
    op.drop_table("view_grants", schema="media")
    op.execute("DROP FUNCTION IF EXISTS media.get_review_asset(uuid, uuid)")
