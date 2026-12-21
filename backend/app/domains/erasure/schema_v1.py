"""SQLAlchemy metadata for S64 erasure tables."""

from sqlalchemy import (
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    Index,
    LargeBinary,
    MetaData,
    Table,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import UUID


def tables(metadata: MetaData) -> tuple[Table, ...]:
    erasure_requests = Table(
        "erasure_requests",
        metadata,
        Column("id", UUID(as_uuid=True), primary_key=True),
        Column("principal_id", UUID(as_uuid=True), nullable=False),
        Column("receipt_digest", Text, nullable=False, unique=True),
        Column("status", Text, nullable=False),
        Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
        Column("completed_at", DateTime(timezone=True), nullable=True),
        Column("expires_at", DateTime(timezone=True), nullable=False),
        CheckConstraint(
            "status IN ('pending', 'running', 'completed', 'failed')",
            name="ck_erasure_requests_status",
        ),
        schema="erasure",
    )
    erasure_tasks = Table(
        "erasure_tasks",
        metadata,
        Column("id", UUID(as_uuid=True), primary_key=True),
        Column(
            "request_id",
            UUID(as_uuid=True),
            ForeignKey("erasure.erasure_requests.id", ondelete="CASCADE"),
            nullable=False,
        ),
        Column("handler", Text, nullable=False),
        Column("status", Text, nullable=False),
        Column("completed_at", DateTime(timezone=True), nullable=True),
        UniqueConstraint("request_id", "handler", name="uq_erasure_tasks_rh"),
        CheckConstraint("status IN ('pending', 'completed')", name="ck_erasure_tasks_status"),
        schema="erasure",
    )
    erasure_journal = Table(
        "erasure_journal",
        metadata,
        Column("id", UUID(as_uuid=True), primary_key=True),
        Column("request_id", UUID(as_uuid=True), nullable=False),
        Column("event_kind", Text, nullable=False),
        Column("recorded_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
        schema="erasure",
    )
    web_deletion_grants = Table(
        "web_deletion_grants",
        metadata,
        Column("id", UUID(as_uuid=True), primary_key=True),
        Column(
            "principal_id",
            UUID(as_uuid=True),
            ForeignKey("identity.principals.id", ondelete="CASCADE"),
            nullable=False,
        ),
        Column("grant_digest", LargeBinary, nullable=False),
        Column(
            "created_at",
            DateTime(timezone=True),
            nullable=False,
            server_default=text("transaction_timestamp()"),
        ),
        Column("expires_at", DateTime(timezone=True), nullable=False),
        Column("consumed_at", DateTime(timezone=True), nullable=True),
        UniqueConstraint("grant_digest", name="uq_web_deletion_grants_digest"),
        CheckConstraint("octet_length(grant_digest) = 32", name="grant_digest"),
        CheckConstraint(
            "expires_at > created_at AND expires_at <= created_at + interval '5 minutes'",
            name="expiry_window",
        ),
        Index("ix_web_deletion_grants_principal", "principal_id"),
        Index("ix_web_deletion_grants_expiry", "expires_at"),
        schema="erasure",
    )
    return (erasure_requests, erasure_tasks, erasure_journal, web_deletion_grants)
