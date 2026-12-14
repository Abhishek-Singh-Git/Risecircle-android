"""SQLAlchemy metadata for S63 infra.retention_runs and infra.purge_receipts."""

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    Integer,
    MetaData,
    Table,
    Text,
    func,
)
from sqlalchemy.dialects.postgresql import UUID


def tables(metadata: MetaData) -> tuple[Table, ...]:
    retention_runs = Table(
        "retention_runs",
        metadata,
        Column("id", UUID(as_uuid=True), primary_key=True),
        Column("kind", Text, nullable=False),
        Column("horizon_hours", Integer, nullable=False),
        Column("status", Text, nullable=False),
        Column("deleted_count", BigInteger, nullable=False, server_default="0"),
        Column("started_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
        Column("finished_at", DateTime(timezone=True), nullable=True),
        CheckConstraint("horizon_hours >= 0", name="ck_retention_runs_horizon"),
        CheckConstraint(
            "status IN ('running', 'completed', 'failed')", name="ck_retention_runs_status"
        ),
        schema="infra",
    )
    purge_receipts = Table(
        "purge_receipts",
        metadata,
        Column("id", UUID(as_uuid=True), primary_key=True),
        Column(
            "run_id",
            UUID(as_uuid=True),
            ForeignKey("infra.retention_runs.id", ondelete="CASCADE"),
            nullable=False,
        ),
        Column("store_name", Text, nullable=False),
        Column("disposition", Text, nullable=False),
        Column("purged_count", BigInteger, nullable=False),
        Column("recorded_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
        CheckConstraint("purged_count >= 0", name="ck_purge_receipts_count"),
        schema="infra",
    )
    return (retention_runs, purge_receipts)
