"""Ownership offers schema metadata for Alembic drift checks."""

from sqlalchemy import (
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
    ownership_offers = Table(
        "ownership_offers",
        metadata,
        Column("id", UUID(as_uuid=True), primary_key=True),
        Column(
            "circle_id",
            UUID(as_uuid=True),
            ForeignKey("circles.circles.id", ondelete="CASCADE"),
            nullable=False,
        ),
        Column("from_leader_id", UUID(as_uuid=True), nullable=False),
        Column("successor_id", UUID(as_uuid=True), nullable=False),
        Column("status", Text, nullable=False, server_default=text("'pending'")),
        Column("expires_at", DateTime(timezone=True), nullable=False),
        Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
        Column("decided_at", DateTime(timezone=True), nullable=True),
        CheckConstraint("from_leader_id <> successor_id", name="offer_distinct_parties"),
        CheckConstraint(
            "status IN ('pending', 'accepted', 'cancelled', 'expired')",
            name="offer_status_valid",
        ),
        Index(
            "uq_ownership_offers_live_circle",
            "circle_id",
            unique=True,
            postgresql_where=text("status = 'pending'"),
        ),
        Index("ix_ownership_offers_successor", "successor_id", "status", "expires_at"),
        schema="circles",
    )
    return (ownership_offers,)
