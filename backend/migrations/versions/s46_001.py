"""S46 media_intents and delete_receipts with FORCE RLS."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "s46_001"
down_revision = "s44_001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("CREATE SCHEMA IF NOT EXISTS media")

    op.create_table(
        "media_intents",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "owner_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("identity.principals.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "attempt_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("challenges.challenge_attempts.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("object_key", sa.Text(), nullable=False, unique=True),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("mime_type", sa.Text(), nullable=False),
        sa.Column("byte_length", sa.BigInteger(), nullable=False),
        sa.Column("sha256_hex", sa.String(length=64), nullable=False),
        sa.Column("state", sa.Text(), nullable=False, server_default="pending_upload"),
        sa.Column("rejection_reason", sa.Text(), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("confirmed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.CheckConstraint("kind IN ('image', 'video')", name="ck_media_intents_kind"),
        sa.CheckConstraint(
            "mime_type IN ('image/jpeg', 'image/png', 'video/mp4')",
            name="ck_media_intents_mime",
        ),
        sa.CheckConstraint(
            "byte_length > 0 AND ("
            "(kind = 'image' AND byte_length <= 8388608) OR "
            "(kind = 'video' AND byte_length <= 26214400))",
            name="ck_media_intents_bytes",
        ),
        sa.CheckConstraint(
            "state IN ('pending_upload', 'confirming', 'confirmed', "
            "'validating', 'ready', 'rejected', 'expired', 'deleted')",
            name="ck_media_intents_state",
        ),
        schema="media",
    )
    op.execute(
        "CREATE UNIQUE INDEX uq_media_intents_live_attempt "
        "ON media.media_intents (attempt_id) "
        "WHERE state IN ('pending_upload', 'confirming', 'confirmed', 'validating', 'ready')"
    )
    op.create_index(
        "ix_media_intents_expiry",
        "media_intents",
        ["state", "expires_at"],
        schema="media",
    )

    op.create_table(
        "delete_receipts",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("intent_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("object_key", sa.Text(), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column(
            "deleted_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.CheckConstraint(
            "reason IN ('expired', 'orphan', 'replaced', 'revoked', 'purged')",
            name="ck_delete_receipts_reason",
        ),
        schema="media",
    )

    op.execute(
        """
        CREATE FUNCTION media.is_eligible_attempt(p_attempt uuid, p_owner uuid)
        RETURNS boolean
        LANGUAGE plpgsql
        STABLE
        SECURITY DEFINER
        SET search_path = pg_catalog, public
        AS $$
        DECLARE
            v_prev text := COALESCE(current_setting('rise.actor', true), '');
            v_ok boolean;
        BEGIN
            PERFORM set_config('rise.actor', p_owner::text, true);
            SELECT EXISTS (
                SELECT 1 FROM challenges.challenge_attempts a
                WHERE a.id = p_attempt
                  AND a.participant_id = p_owner
                  AND a.mode = 'manual_proof'
                  AND a.state IN ('accepted', 'submitted')
                  AND a.deadline > now()
            ) INTO v_ok;
            PERFORM set_config('rise.actor', v_prev, true);
            RETURN v_ok;
        END;
        $$;

        REVOKE ALL ON FUNCTION media.is_eligible_attempt(uuid, uuid) FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION media.is_eligible_attempt(uuid, uuid) TO api, worker;
        """
    )

    op.execute("GRANT USAGE ON SCHEMA media TO api, worker")
    op.execute(
        "GRANT SELECT, INSERT, UPDATE, DELETE ON "
        "media.media_intents, media.delete_receipts TO api, worker"
    )

    for tbl in ("media_intents", "delete_receipts"):
        op.execute(f"ALTER TABLE media.{tbl} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE media.{tbl} FORCE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY media_{tbl}_worker ON media.{tbl} "
            "FOR ALL USING (current_setting('rise.scope', true) LIKE 'worker:%') "
            "WITH CHECK (current_setting('rise.scope', true) LIKE 'worker:%')"
        )

    op.execute(
        "CREATE POLICY media_intents_owner ON media.media_intents FOR ALL "
        "USING (owner_id = NULLIF(current_setting('rise.actor', true), '')::uuid) "
        "WITH CHECK (owner_id = NULLIF(current_setting('rise.actor', true), '')::uuid)"
    )
    op.execute(
        "CREATE POLICY media_delete_receipts_api ON media.delete_receipts FOR INSERT "
        "WITH CHECK (true)"
    )


def downgrade() -> None:
    op.drop_table("delete_receipts", schema="media")
    op.drop_table("media_intents", schema="media")
    op.execute("DROP FUNCTION IF EXISTS media.is_eligible_attempt(uuid, uuid)")
    op.execute("DROP SCHEMA IF EXISTS media CASCADE")
