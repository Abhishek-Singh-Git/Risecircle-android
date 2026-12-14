"""S47 media_assets table with FORCE RLS."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "s47_001"
down_revision = "s46_001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "media_assets",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "intent_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("media.media_intents.id", ondelete="CASCADE"),
            nullable=False,
            unique=True,
        ),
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
        sa.Column("sanitized_key", sa.Text(), nullable=False, unique=True),
        sa.Column("mime_type", sa.Text(), nullable=False),
        sa.Column("byte_length", sa.BigInteger(), nullable=False),
        sa.Column("width", sa.Integer(), nullable=False),
        sa.Column("height", sa.Integer(), nullable=False),
        sa.Column("duration_ms", sa.Integer(), nullable=True),
        sa.Column("sha256_hex", sa.String(length=64), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("attached_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.CheckConstraint(
            "mime_type IN ('image/jpeg', 'image/png', 'video/mp4')",
            name="ck_media_assets_mime",
        ),
        sa.CheckConstraint("byte_length > 0", name="ck_media_assets_bytes"),
        sa.CheckConstraint("width > 0 AND height > 0", name="ck_media_assets_dims"),
        sa.CheckConstraint(
            "duration_ms IS NULL OR (duration_ms > 0 AND duration_ms <= 10000)",
            name="ck_media_assets_duration",
        ),
        schema="media",
    )
    op.create_index(
        "ix_media_assets_unattached_exp",
        "media_assets",
        ["attached_at", "expires_at"],
        schema="media",
    )

    op.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON media.media_assets TO api, worker")
    op.execute("ALTER TABLE media.media_assets ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE media.media_assets FORCE ROW LEVEL SECURITY")
    op.execute(
        "CREATE POLICY media_assets_worker ON media.media_assets "
        "FOR ALL USING (current_setting('rise.scope', true) LIKE 'worker:%') "
        "WITH CHECK (current_setting('rise.scope', true) LIKE 'worker:%')"
    )
    op.execute(
        "CREATE POLICY media_assets_owner_read ON media.media_assets FOR SELECT "
        "USING (owner_id = NULLIF(current_setting('rise.actor', true), '')::uuid)"
    )


def downgrade() -> None:
    op.drop_table("media_assets", schema="media")
