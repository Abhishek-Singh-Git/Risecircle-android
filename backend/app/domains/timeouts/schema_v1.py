"""Timeouts schema metadata for S39 timeout_leases."""

from sqlalchemy import (
    BigInteger,
    Boolean,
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
    timeout_leases = Table(
        "timeout_leases",
        metadata,
        Column("id", UUID(as_uuid=True), primary_key=True),
        Column("activation_id", UUID(as_uuid=True), nullable=False, unique=True),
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
        Column("status", Text, nullable=False, server_default="active"),
        Column("started_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
        Column("expires_at", DateTime(timezone=True), nullable=False),
        Column("ended_at", DateTime(timezone=True), nullable=True),
        Column("device_obeyed", Boolean, nullable=True),
        CheckConstraint("duration_seconds BETWEEN 60 AND 1800", name="ck_timeout_leases_dur"),
        CheckConstraint("expires_at > started_at", name="ck_timeout_leases_window"),
        CheckConstraint(
            "status IN ('active', 'expired', 'overridden', 'revoked')",
            name="ck_timeout_leases_status",
        ),
        Index(
            "ix_timeout_leases_active_doer_app",
            "doer_id",
            "app_package",
            unique=True,
            postgresql_where=text("status = 'active'"),
        ),
        schema="timeouts",
    )

    return (timeout_leases,)
