"""Circles schema metadata for Alembic drift checks."""

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    Index,
    MetaData,
    SmallInteger,
    Table,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import UUID


def tables(metadata: MetaData) -> tuple[Table, ...]:
    circles = Table(
        "circles",
        metadata,
        Column("id", UUID(as_uuid=True), primary_key=True),
        Column("name_display", Text, nullable=False),
        Column("name_normalized", Text, nullable=False),
        Column("capacity", SmallInteger, nullable=False),
        Column("invite_secret_hash", Text, nullable=False),
        Column("invite_generation", BigInteger, nullable=False, server_default=text("1")),
        Column("leader_id", UUID(as_uuid=True), nullable=False),
        Column("state", Text, nullable=False, server_default=text("'active'")),
        Column("version", BigInteger, nullable=False, server_default=text("1")),
        Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
        Column("updated_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
        CheckConstraint("capacity BETWEEN 2 AND 20", name="capacity_bounds"),
        CheckConstraint("char_length(name_normalized) BETWEEN 3 AND 48", name="name_len"),
        CheckConstraint("invite_generation >= 1", name="invite_gen_positive"),
        CheckConstraint("state IN ('active', 'disbanded')", name="circle_state_valid"),
        UniqueConstraint("name_normalized", name="uq_circles_name_normalized"),
        UniqueConstraint("id", "leader_id", name="uq_circles_id_leader"),
        schema="circles",
    )

    membership_periods = Table(
        "membership_periods",
        metadata,
        Column("id", UUID(as_uuid=True), primary_key=True),
        Column(
            "circle_id",
            UUID(as_uuid=True),
            ForeignKey("circles.circles.id", ondelete="CASCADE"),
            nullable=False,
        ),
        Column("principal_id", UUID(as_uuid=True), nullable=False),
        Column("role", Text, nullable=False),
        Column("joined_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
        Column("ended_at", DateTime(timezone=True), nullable=True),
        Column("end_reason", Text, nullable=True),
        CheckConstraint("role IN ('leader', 'member')", name="membership_role_valid"),
        CheckConstraint(
            "(ended_at IS NULL AND end_reason IS NULL) OR (ended_at IS NOT NULL)",
            name="membership_end_consistent",
        ),
        Index(
            "uq_membership_live_pair",
            "circle_id",
            "principal_id",
            unique=True,
            postgresql_where=text("ended_at IS NULL"),
        ),
        Index("ix_membership_principal_live", "principal_id", "ended_at"),
        schema="circles",
    )

    join_requests = Table(
        "join_requests",
        metadata,
        Column("id", UUID(as_uuid=True), primary_key=True),
        Column(
            "circle_id",
            UUID(as_uuid=True),
            ForeignKey("circles.circles.id", ondelete="CASCADE"),
            nullable=False,
        ),
        Column("requester_id", UUID(as_uuid=True), nullable=False),
        Column("invite_generation", BigInteger, nullable=False),
        Column("status", Text, nullable=False, server_default=text("'pending'")),
        Column("expires_at", DateTime(timezone=True), nullable=False),
        Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
        Column("decided_at", DateTime(timezone=True), nullable=True),
        CheckConstraint(
            "status IN ('pending', 'accepted', 'rejected', 'withdrawn', "
            "'cancelled_rotation', 'expired')",
            name="join_status_valid",
        ),
        Index(
            "uq_join_requests_pending_pair",
            "circle_id",
            "requester_id",
            unique=True,
            postgresql_where=text("status = 'pending'"),
        ),
        Index("ix_join_requests_requester", "requester_id", "status", "expires_at"),
        schema="circles",
    )

    return (circles, membership_periods, join_requests)
