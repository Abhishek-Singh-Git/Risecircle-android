"""Support schema metadata for S37 support_actions, daily_counters, and contract_counters."""

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Column,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    MetaData,
    Table,
    Text,
    func,
)
from sqlalchemy.dialects.postgresql import UUID


def tables(metadata: MetaData) -> tuple[Table, ...]:
    support_actions = Table(
        "support_actions",
        metadata,
        Column("id", UUID(as_uuid=True), primary_key=True),
        Column("effect_id", UUID(as_uuid=True), nullable=False, unique=True),
        Column(
            "circle_id",
            UUID(as_uuid=True),
            ForeignKey("circles.circles.id", ondelete="CASCADE"),
            nullable=False,
        ),
        Column(
            "contract_id",
            UUID(as_uuid=True),
            ForeignKey("consent.contracts.id", ondelete="CASCADE"),
            nullable=True,
        ),
        Column(
            "sender_id",
            UUID(as_uuid=True),
            ForeignKey("identity.principals.id", ondelete="CASCADE"),
            nullable=True,
        ),
        Column(
            "target_id",
            UUID(as_uuid=True),
            ForeignKey("identity.principals.id", ondelete="CASCADE"),
            nullable=False,
        ),
        Column("kind", Text, nullable=False),
        Column("message", Text, nullable=False),
        Column("local_date", Date, nullable=False),
        Column("contract_version", BigInteger, nullable=True),
        Column("status", Text, nullable=False, server_default="sent"),
        Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
        CheckConstraint(
            "kind IN ('nudge', 'reminder', 'partner_alert')",
            name="ck_support_actions_kind",
        ),
        CheckConstraint(
            "status IN ('sent', 'revoked', 'moderated')",
            name="ck_support_actions_status",
        ),
        CheckConstraint(
            "char_length(message) BETWEEN 1 AND 160",
            name="ck_support_actions_msg_len",
        ),
        CheckConstraint(
            "sender_id IS NULL OR sender_id <> target_id",
            name="ck_support_actions_no_self",
        ),
        CheckConstraint(
            "kind <> 'nudge' OR sender_id IS NOT NULL",
            name="ck_support_actions_nudge_author",
        ),
        Index("ix_support_actions_target_date", "target_id", "local_date"),
        Index("ix_support_actions_sender_date", "sender_id", "local_date"),
        schema="support",
    )

    daily_counters = Table(
        "daily_counters",
        metadata,
        Column(
            "party_id",
            UUID(as_uuid=True),
            ForeignKey("identity.principals.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        Column("kind", Text, primary_key=True),
        Column("local_date", Date, primary_key=True),
        Column("scope", Text, primary_key=True),
        Column("count", Integer, nullable=False, server_default="0"),
        Column("cap", Integer, nullable=False),
        Column("updated_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
        CheckConstraint("count >= 0", name="ck_daily_counters_count_nonneg"),
        CheckConstraint("cap >= 0", name="ck_daily_counters_cap_nonneg"),
        CheckConstraint("count <= cap", name="ck_daily_counters_within_cap"),
        schema="support",
    )

    contract_counters = Table(
        "contract_counters",
        metadata,
        Column(
            "contract_id",
            UUID(as_uuid=True),
            ForeignKey("consent.contracts.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        Column("kind", Text, primary_key=True),
        Column("local_date", Date, primary_key=True),
        Column("count", Integer, nullable=False, server_default="0"),
        Column("updated_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
        CheckConstraint("count >= 0", name="ck_contract_counters_count_nonneg"),
        schema="support",
    )

    return support_actions, daily_counters, contract_counters
