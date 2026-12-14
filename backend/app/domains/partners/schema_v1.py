"""Partners schema metadata for S34 availability, assignments, and helper day load."""

from sqlalchemy import (
    BigInteger,
    Boolean,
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
    text,
)
from sqlalchemy.dialects.postgresql import UUID


def tables(metadata: MetaData) -> tuple[Table, ...]:
    helper_availability = Table(
        "helper_availability",
        metadata,
        Column(
            "circle_id",
            UUID(as_uuid=True),
            ForeignKey("circles.circles.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        Column(
            "helper_id",
            UUID(as_uuid=True),
            ForeignKey("identity.principals.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        Column("local_date", Date, primary_key=True),
        Column("available", Boolean, nullable=False),
        Column("updated_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
        schema="partners",
    )

    partner_assignments = Table(
        "partner_assignments",
        metadata,
        Column("id", UUID(as_uuid=True), primary_key=True),
        Column(
            "circle_id",
            UUID(as_uuid=True),
            ForeignKey("circles.circles.id", ondelete="CASCADE"),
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
        Column("local_date", Date, nullable=False),
        Column(
            "contract_id",
            UUID(as_uuid=True),
            ForeignKey("consent.contracts.id", ondelete="CASCADE"),
            nullable=False,
        ),
        Column("contract_version", BigInteger, nullable=False),
        Column("state", Text, nullable=False),
        Column("expires_at", DateTime(timezone=True), nullable=False),
        Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
        Column("updated_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
        CheckConstraint("doer_id <> helper_id", name="ck_partner_assignments_no_self"),
        CheckConstraint(
            "state IN ('active', 'withdrawn', 'expired')",
            name="ck_partner_assignments_state",
        ),
        Index(
            "ix_partner_assignments_active_doer",
            "circle_id",
            "doer_id",
            "local_date",
            unique=True,
            postgresql_where=text("state = 'active'"),
        ),
        schema="partners",
    )

    helper_day_load = Table(
        "helper_day_load",
        metadata,
        Column(
            "helper_id",
            UUID(as_uuid=True),
            ForeignKey("identity.principals.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        Column("local_date", Date, primary_key=True),
        Column("assigned_count", Integer, nullable=False, server_default=text("0")),
        Column("updated_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
        CheckConstraint("assigned_count BETWEEN 0 AND 2", name="ck_helper_day_load_cap"),
        schema="partners",
    )

    return (helper_availability, partner_assignments, helper_day_load)
