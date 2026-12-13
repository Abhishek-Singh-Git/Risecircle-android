"""Safety schema metadata for Alembic drift checks."""

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    Index,
    MetaData,
    Table,
    Text,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import UUID


def tables(metadata: MetaData) -> tuple[Table, ...]:
    user_blocks = Table(
        "user_blocks",
        metadata,
        Column("id", UUID(as_uuid=True), primary_key=True),
        Column("blocker_id", UUID(as_uuid=True), nullable=False),
        Column("blocked_id", UUID(as_uuid=True), nullable=False),
        Column("active", Boolean, nullable=False, server_default=text("true")),
        Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
        Column("updated_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
        CheckConstraint("blocker_id <> blocked_id", name="no_self_block"),
        Index("ix_user_blocks_blocker", "blocker_id", "active"),
        Index("ix_user_blocks_blocked", "blocked_id", "active"),
        Index(
            "uq_user_blocks_active_pair",
            "blocker_id",
            "blocked_id",
            unique=True,
            postgresql_where=text("active"),
        ),
        schema="safety",
    )

    safety_reports = Table(
        "safety_reports",
        metadata,
        Column("id", UUID(as_uuid=True), primary_key=True),
        Column("reporter_id", UUID(as_uuid=True), nullable=False),
        Column("kind", Text, nullable=False),
        Column("target_id", UUID(as_uuid=True), nullable=False),
        Column("reason", Text, nullable=False),
        Column("status", Text, nullable=False, server_default=text("'open'")),
        Column("escalation_due_at", DateTime(timezone=True), nullable=False),
        Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
        CheckConstraint("char_length(reason) BETWEEN 1 AND 500", name="reason_len"),
        CheckConstraint(
            "status IN ('open', 'restricted', 'dismissed', 'escalated')",
            name="report_status_valid",
        ),
        Index("ix_safety_reports_status_due", "status", "escalation_due_at"),
        schema="safety",
    )

    moderation_actions = Table(
        "moderation_actions",
        metadata,
        Column("id", UUID(as_uuid=True), primary_key=True),
        Column(
            "report_id",
            UUID(as_uuid=True),
            ForeignKey("safety.safety_reports.id", ondelete="CASCADE"),
            nullable=False,
        ),
        Column("admin_principal_id", UUID(as_uuid=True), nullable=False),
        Column("action", Text, nullable=False),
        Column("reason", Text, nullable=False),
        Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
        CheckConstraint(
            "action IN ('restrict_content', 'restrict_access', 'dismiss', 'escalate')",
            name="action_valid",
        ),
        CheckConstraint("char_length(reason) BETWEEN 1 AND 500", name="action_reason_len"),
        Index("ix_moderation_actions_report", "report_id", "created_at"),
        schema="safety",
    )

    return (user_blocks, safety_reports, moderation_actions)
