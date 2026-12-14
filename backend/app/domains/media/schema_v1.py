"""SQLAlchemy metadata for S46 media_intents and delete_receipts."""

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    MetaData,
    String,
    Table,
    Text,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import UUID


def tables(metadata: MetaData) -> tuple[Table, ...]:
    media_intents = Table(
        "media_intents",
        metadata,
        Column("id", UUID(as_uuid=True), primary_key=True),
        Column(
            "owner_id",
            UUID(as_uuid=True),
            ForeignKey("identity.principals.id", ondelete="CASCADE"),
            nullable=False,
        ),
        Column(
            "attempt_id",
            UUID(as_uuid=True),
            ForeignKey("challenges.challenge_attempts.id", ondelete="CASCADE"),
            nullable=False,
        ),
        Column("object_key", Text, nullable=False, unique=True),
        Column("kind", Text, nullable=False),
        Column("mime_type", Text, nullable=False),
        Column("byte_length", BigInteger, nullable=False),
        Column("sha256_hex", String(64), nullable=False),
        Column("state", Text, nullable=False, server_default="pending_upload"),
        Column("rejection_reason", Text, nullable=True),
        Column("expires_at", DateTime(timezone=True), nullable=False),
        Column("confirmed_at", DateTime(timezone=True), nullable=True),
        Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
        Column("updated_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
        CheckConstraint("kind IN ('image', 'video')", name="ck_media_intents_kind"),
        CheckConstraint(
            "mime_type IN ('image/jpeg', 'image/png', 'video/mp4')",
            name="ck_media_intents_mime",
        ),
        CheckConstraint(
            "byte_length > 0 AND ("
            "(kind = 'image' AND byte_length <= 8388608) OR "
            "(kind = 'video' AND byte_length <= 26214400))",
            name="ck_media_intents_bytes",
        ),
        CheckConstraint(
            "state IN ('pending_upload', 'confirming', 'confirmed', "
            "'validating', 'ready', 'rejected', 'expired', 'deleted')",
            name="ck_media_intents_state",
        ),
        Index("ix_media_intents_expiry", "state", "expires_at"),
        Index(
            "uq_media_intents_live_attempt",
            "attempt_id",
            unique=True,
            postgresql_where=text(
                "state IN ('pending_upload', 'confirming', 'confirmed', 'validating', 'ready')"
            ),
        ),
        schema="media",
    )
    delete_receipts = Table(
        "delete_receipts",
        metadata,
        Column("id", UUID(as_uuid=True), primary_key=True),
        Column("intent_id", UUID(as_uuid=True), nullable=False),
        Column("object_key", Text, nullable=False),
        Column("reason", Text, nullable=False),
        Column("deleted_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
        CheckConstraint(
            "reason IN ('expired', 'orphan', 'replaced', 'revoked', 'purged')",
            name="ck_delete_receipts_reason",
        ),
        schema="media",
    )
    media_assets = Table(
        "media_assets",
        metadata,
        Column("id", UUID(as_uuid=True), primary_key=True),
        Column(
            "intent_id",
            UUID(as_uuid=True),
            ForeignKey("media.media_intents.id", ondelete="CASCADE"),
            nullable=False,
            unique=True,
        ),
        Column(
            "owner_id",
            UUID(as_uuid=True),
            ForeignKey("identity.principals.id", ondelete="CASCADE"),
            nullable=False,
        ),
        Column(
            "attempt_id",
            UUID(as_uuid=True),
            ForeignKey("challenges.challenge_attempts.id", ondelete="CASCADE"),
            nullable=False,
        ),
        Column("sanitized_key", Text, nullable=False, unique=True),
        Column("mime_type", Text, nullable=False),
        Column("byte_length", BigInteger, nullable=False),
        Column("width", Integer, nullable=False),
        Column("height", Integer, nullable=False),
        Column("duration_ms", Integer, nullable=True),
        Column("sha256_hex", String(64), nullable=False),
        Column("expires_at", DateTime(timezone=True), nullable=False),
        Column("attached_at", DateTime(timezone=True), nullable=True),
        Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
        CheckConstraint(
            "mime_type IN ('image/jpeg', 'image/png', 'video/mp4')",
            name="ck_media_assets_mime",
        ),
        CheckConstraint("byte_length > 0", name="ck_media_assets_bytes"),
        CheckConstraint("width > 0 AND height > 0", name="ck_media_assets_dims"),
        CheckConstraint(
            "duration_ms IS NULL OR (duration_ms > 0 AND duration_ms <= 10000)",
            name="ck_media_assets_duration",
        ),
        Index("ix_media_assets_unattached_exp", "attached_at", "expires_at"),
        schema="media",
    )
    view_grants = Table(
        "view_grants",
        metadata,
        Column("id", UUID(as_uuid=True), primary_key=True),
        Column("jti", UUID(as_uuid=True), nullable=False, unique=True),
        Column("sid", UUID(as_uuid=True), nullable=False),
        Column(
            "asset_id",
            UUID(as_uuid=True),
            ForeignKey("media.media_assets.id", ondelete="CASCADE"),
            nullable=False,
        ),
        Column(
            "attempt_id",
            UUID(as_uuid=True),
            ForeignKey("challenges.challenge_attempts.id", ondelete="CASCADE"),
            nullable=False,
        ),
        Column(
            "reviewer_id",
            UUID(as_uuid=True),
            ForeignKey("identity.principals.id", ondelete="CASCADE"),
            nullable=False,
        ),
        Column("opaque_token", Text, nullable=False, unique=True),
        Column("expires_at", DateTime(timezone=True), nullable=False),
        Column("claimed_at", DateTime(timezone=True), nullable=True),
        Column("lease_end", DateTime(timezone=True), nullable=True),
        Column("confirmed_at", DateTime(timezone=True), nullable=True),
        Column("revoked_at", DateTime(timezone=True), nullable=True),
        Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
        Index(
            "uq_view_grants_active_asset",
            "asset_id",
            unique=True,
            postgresql_where=text("revoked_at IS NULL AND confirmed_at IS NULL"),
        ),
        schema="media",
    )
    purge_receipts = Table(
        "purge_receipts",
        metadata,
        Column("id", UUID(as_uuid=True), primary_key=True),
        Column("asset_id", UUID(as_uuid=True), nullable=False),
        Column("sanitized_key", Text, nullable=False),
        Column("reason", Text, nullable=False),
        Column("completed_at", DateTime(timezone=True), nullable=True),
        Column("attempts", Integer, nullable=False, server_default="0"),
        Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
        CheckConstraint(
            "reason IN ('confirmed', 'expired', 'lease_expired', 'revoked', 'resolved', 'aborted')",
            name="ck_purge_receipts_reason",
        ),
        schema="media",
    )
    return (media_intents, delete_receipts, media_assets, view_grants, purge_receipts)
