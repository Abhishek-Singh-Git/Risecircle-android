"""Sync schema metadata for S24 stream_heads and stream_changes."""

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Column,
    DateTime,
    Index,
    MetaData,
    Table,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID


def tables(metadata: MetaData) -> tuple[Table, ...]:
    stream_heads = Table(
        "stream_heads",
        metadata,
        Column("stream_type", Text, primary_key=True),
        Column("stream_id", UUID(as_uuid=True), primary_key=True),
        Column("head_seq", BigInteger, nullable=False),
        Column("min_retained_seq", BigInteger, nullable=False),
        Column("updated_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
        CheckConstraint("stream_type IN ('user', 'circle')", name="ck_stream_heads_type"),
        CheckConstraint("head_seq >= 0", name="ck_stream_heads_seq_nonneg"),
        CheckConstraint("min_retained_seq >= 1", name="ck_stream_heads_min_pos"),
        schema="sync",
    )

    stream_changes = Table(
        "stream_changes",
        metadata,
        Column("id", UUID(as_uuid=True), primary_key=True),
        Column("stream_type", Text, nullable=False),
        Column("stream_id", UUID(as_uuid=True), nullable=False),
        Column("seq", BigInteger, nullable=False),
        Column("event_id", UUID(as_uuid=True), nullable=False),
        Column("event_kind", Text, nullable=False),
        Column("resource_id", UUID(as_uuid=True), nullable=False),
        Column("actor_id", UUID(as_uuid=True), nullable=True),
        Column("payload", JSONB, nullable=False),
        Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
        Column("expires_at", DateTime(timezone=True), nullable=False),
        CheckConstraint("stream_type IN ('user', 'circle')", name="ck_stream_changes_type"),
        CheckConstraint("seq >= 1", name="ck_stream_changes_seq_pos"),
        UniqueConstraint("stream_type", "stream_id", "seq", name="uq_stream_changes_stream_seq"),
        UniqueConstraint(
            "stream_type", "stream_id", "event_id", name="uq_stream_changes_stream_event"
        ),
        Index("ix_stream_changes_expires", "expires_at"),
        schema="sync",
    )

    return (stream_heads, stream_changes)
