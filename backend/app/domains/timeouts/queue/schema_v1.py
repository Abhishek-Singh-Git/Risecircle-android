"""Timeout queue schema metadata for S40 timeout_queue."""

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    MetaData,
    Table,
    Text,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import UUID


def tables(metadata: MetaData) -> tuple[Table, ...]:
    timeout_queue = Table(
        "timeout_queue",
        metadata,
        Column("id", UUID(as_uuid=True), primary_key=True),
        Column("request_key", UUID(as_uuid=True), nullable=False, unique=True),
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
            nullable=False,
        ),
        Column(
            "episode_id",
            UUID(as_uuid=True),
            ForeignKey("interventions.episodes.id", ondelete="CASCADE"),
            nullable=False,
        ),
        Column(
            "doer_id",
            UUID(as_uuid=True),
            ForeignKey("identity.principals.id", ondelete="CASCADE"),
            nullable=False,
        ),
        Column(
            "helper_id",
            UUID(as_uuid=True),
            ForeignKey("identity.principals.id", ondelete="CASCADE"),
            nullable=False,
        ),
        Column("app_package", Text, nullable=False),
        Column("contract_version", BigInteger, nullable=False),
        Column("duration_seconds", Integer, nullable=False),
        Column("status", Text, nullable=False, server_default="waiting"),
        Column("cancel_reason", Text, nullable=True),
        Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
        Column("expires_at", DateTime(timezone=True), nullable=False),
        Column("promoted_lease_id", UUID(as_uuid=True), nullable=True),
        CheckConstraint("duration_seconds BETWEEN 60 AND 1800", name="ck_timeout_queue_dur"),
        CheckConstraint("expires_at > created_at", name="ck_timeout_queue_ttl"),
        CheckConstraint(
            "status IN ('waiting', 'promoted', 'cancelled', 'expired', 'denied')",
            name="ck_timeout_queue_status",
        ),
        Index(
            "ix_timeout_queue_waiting_doer_app",
            "doer_id",
            "app_package",
            unique=True,
            postgresql_where=text("status = 'waiting'"),
        ),
        Index("ix_timeout_queue_fifo", "created_at", "id"),
        Index("ix_timeout_queue_due", "expires_at"),
        schema="timeouts",
    )

    return (timeout_queue,)
