"""Chat schema metadata for S25 messages and reactions."""

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    Index,
    MetaData,
    Table,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import UUID


def tables(metadata: MetaData) -> tuple[Table, ...]:
    messages = Table(
        "messages",
        metadata,
        Column("id", UUID(as_uuid=True), primary_key=True),
        Column(
            "circle_id",
            UUID(as_uuid=True),
            ForeignKey("circles.circles.id", ondelete="CASCADE"),
            nullable=False,
        ),
        Column(
            "sender_id",
            UUID(as_uuid=True),
            ForeignKey("identity.principals.id", ondelete="CASCADE"),
            nullable=False,
        ),
        Column("client_uuid", UUID(as_uuid=True), nullable=False),
        Column("body", Text, nullable=True),
        Column("version", BigInteger, nullable=False, server_default=text("1")),
        Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
        Column("deleted_at", DateTime(timezone=True), nullable=True),
        Column("expires_at", DateTime(timezone=True), nullable=False),
        UniqueConstraint("sender_id", "client_uuid", name="uq_chat_messages_sender_client_uuid"),
        CheckConstraint("version >= 1", name="ck_chat_messages_version_pos"),
        CheckConstraint(
            "(deleted_at IS NULL AND body IS NOT NULL AND char_length(body) BETWEEN 1 AND 2000) "
            "OR (deleted_at IS NOT NULL AND body IS NULL)",
            name="ck_chat_messages_body_tombstone",
        ),
        Index(
            "ix_chat_messages_circle_live",
            "circle_id",
            "created_at",
            "id",
            postgresql_where=text("deleted_at IS NULL"),
        ),
        schema="chat",
    )

    reactions = Table(
        "reactions",
        metadata,
        Column("id", UUID(as_uuid=True), primary_key=True),
        Column(
            "message_id",
            UUID(as_uuid=True),
            ForeignKey("chat.messages.id", ondelete="CASCADE"),
            nullable=False,
        ),
        Column(
            "actor_id",
            UUID(as_uuid=True),
            ForeignKey("identity.principals.id", ondelete="CASCADE"),
            nullable=False,
        ),
        Column("kind", Text, nullable=False),
        Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
        Column("updated_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
        UniqueConstraint("message_id", "actor_id", name="uq_chat_reactions_message_actor"),
        CheckConstraint("kind IN ('heart', 'clap', 'thumbs_up')", name="ck_chat_reactions_kind"),
        schema="chat",
    )

    return (messages, reactions)
