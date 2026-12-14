"""Notifications schema metadata for Alembic drift checks."""

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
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
    notification_prefs = Table(
        "notification_prefs",
        metadata,
        Column("id", UUID(as_uuid=True), primary_key=True),
        Column("principal_id", UUID(as_uuid=True), nullable=False),
        Column("category", Text, nullable=False),
        Column("push_enabled", Boolean, nullable=False, server_default=text("false")),
        Column("quiet_hours_enabled", Boolean, nullable=False, server_default=text("true")),
        Column("updated_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
        CheckConstraint(
            "category IN ('membership', 'support', 'challenges', 'chat', 'rituals')",
            name="pref_category_valid",
        ),
        UniqueConstraint("principal_id", "category", name="uq_notification_prefs_user_category"),
        schema="notifications",
    )

    inbox_items = Table(
        "inbox_items",
        metadata,
        Column("id", UUID(as_uuid=True), primary_key=True),
        Column("principal_id", UUID(as_uuid=True), nullable=False),
        Column("event_id", UUID(as_uuid=True), nullable=False),
        Column("category", Text, nullable=False),
        Column("target_kind", Text, nullable=False),
        Column("target_id", UUID(as_uuid=True), nullable=False),
        Column("actor_id", UUID(as_uuid=True), nullable=True),
        Column("summary", Text, nullable=False),
        Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
        Column("expires_at", DateTime(timezone=True), nullable=False),
        Column("read_at", DateTime(timezone=True), nullable=True),
        CheckConstraint(
            "category IN ('membership', 'support', 'challenges', 'chat', 'rituals')",
            name="inbox_category_valid",
        ),
        CheckConstraint("char_length(summary) BETWEEN 1 AND 140", name="inbox_summary_len"),
        UniqueConstraint(
            "principal_id",
            "event_id",
            "category",
            name="uq_inbox_items_user_event_category",
        ),
        Index("ix_inbox_items_unread_user_date", "principal_id", "read_at", "created_at"),
        schema="notifications",
    )

    return (notification_prefs, inbox_items)
