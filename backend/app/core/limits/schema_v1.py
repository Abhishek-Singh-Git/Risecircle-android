"""Frozen S07 admission schema."""

import sqlalchemy as sa


def buckets(metadata: sa.MetaData) -> sa.Table:
    return sa.Table(
        "safety_limit_buckets",
        metadata,
        sa.Column("bucket", sa.LargeBinary, primary_key=True),
        sa.Column("operation", sa.String(32), primary_key=True),
        sa.Column("hits", sa.SmallInteger, nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("octet_length(bucket)=32 AND hits >= 1", name="bounds"),
        sa.CheckConstraint(
            "operation IN ('safety.revoke','safety.exit','safety.delete')", name="operation"
        ),
        sa.Index("ix_safety_expiry", "expires_at"),
        schema="infra",
    )
