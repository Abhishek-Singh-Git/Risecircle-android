"""Activity schema metadata for S28 activity_logs."""

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Column,
    Date,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    MetaData,
    Table,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import UUID


def tables(metadata: MetaData) -> tuple[Table, ...]:
    activity_logs = Table(
        "activity_logs",
        metadata,
        Column("id", UUID(as_uuid=True), primary_key=True),
        Column(
            "owner_id",
            UUID(as_uuid=True),
            ForeignKey("identity.principals.id", ondelete="CASCADE"),
            nullable=False,
        ),
        Column("goal_id", UUID(as_uuid=True), nullable=False),
        Column(
            "instance_id",
            UUID(as_uuid=True),
            ForeignKey("goals.goal_instances.id", ondelete="CASCADE"),
            nullable=False,
        ),
        Column("client_uuid", UUID(as_uuid=True), nullable=False),
        Column("local_date", Date, nullable=False),
        Column("amount", Integer, nullable=False),
        Column("version", BigInteger, nullable=False, server_default=text("1")),
        Column("logged_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
        Column("updated_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
        Column("deleted_at", DateTime(timezone=True), nullable=True),
        ForeignKeyConstraint(
            ["goal_id", "owner_id"],
            ["goals.goals.id", "goals.goals.owner_id"],
            ondelete="CASCADE",
            name="fk_activity_logs_goal_owner",
        ),
        UniqueConstraint("owner_id", "client_uuid", name="uq_activity_logs_owner_client_uuid"),
        CheckConstraint("amount BETWEEN 1 AND 10000", name="ck_activity_logs_amount"),
        CheckConstraint("version >= 1", name="ck_activity_logs_version_pos"),
        Index(
            "ix_activity_logs_owner_live",
            "owner_id",
            "logged_at",
            "id",
            postgresql_where=text("deleted_at IS NULL"),
        ),
        Index(
            "ix_activity_logs_instance_live",
            "instance_id",
            postgresql_where=text("deleted_at IS NULL"),
        ),
        schema="activity",
    )

    return (activity_logs,)
