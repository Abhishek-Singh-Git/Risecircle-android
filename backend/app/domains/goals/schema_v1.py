"""Goals schema metadata for S27 goals, goal_revisions, and goal_instances."""

from sqlalchemy import (
    BigInteger,
    Boolean,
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
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import UUID


def tables(metadata: MetaData) -> tuple[Table, ...]:
    goals = Table(
        "goals",
        metadata,
        Column("id", UUID(as_uuid=True), primary_key=True),
        Column(
            "owner_id",
            UUID(as_uuid=True),
            ForeignKey("identity.principals.id", ondelete="CASCADE"),
            nullable=False,
        ),
        Column("title", Text, nullable=False),
        Column("unit", Text, nullable=False),
        Column("version", BigInteger, nullable=False, server_default=text("1")),
        Column("created_local_date", Date, nullable=False),
        Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
        Column("updated_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
        Column("deleted_at", DateTime(timezone=True), nullable=True),
        UniqueConstraint("id", "owner_id", name="uq_goals_id_owner"),
        CheckConstraint("char_length(title) BETWEEN 1 AND 100", name="ck_goals_title_len"),
        CheckConstraint("unit IN ('count', 'minutes')", name="ck_goals_unit"),
        CheckConstraint("version >= 1", name="ck_goals_version_pos"),
        Index(
            "ix_goals_owner_live",
            "owner_id",
            postgresql_where=text("deleted_at IS NULL"),
        ),
        schema="goals",
    )

    goal_revisions = Table(
        "goal_revisions",
        metadata,
        Column("id", UUID(as_uuid=True), primary_key=True),
        Column("goal_id", UUID(as_uuid=True), nullable=False),
        Column("owner_id", UUID(as_uuid=True), nullable=False),
        Column("effective_date", Date, nullable=False),
        Column("daily_target", Integer, nullable=False),
        Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
        ForeignKeyConstraint(
            ["goal_id", "owner_id"],
            ["goals.goals.id", "goals.goals.owner_id"],
            ondelete="CASCADE",
            name="fk_goal_revisions_goal_owner",
        ),
        UniqueConstraint("goal_id", "effective_date", name="uq_goal_revisions_goal_date"),
        CheckConstraint("daily_target BETWEEN 1 AND 10000", name="ck_goal_revisions_target"),
        schema="goals",
    )

    goal_instances = Table(
        "goal_instances",
        metadata,
        Column("id", UUID(as_uuid=True), primary_key=True),
        Column("goal_id", UUID(as_uuid=True), nullable=False),
        Column("owner_id", UUID(as_uuid=True), nullable=False),
        Column("local_date", Date, nullable=False),
        Column("target_snapshot", Integer, nullable=False),
        Column("unit_snapshot", Text, nullable=False),
        Column("logged_total", Integer, nullable=False, server_default=text("0")),
        Column("kept", Boolean, nullable=False, server_default=text("false")),
        Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
        Column("updated_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
        ForeignKeyConstraint(
            ["goal_id", "owner_id"],
            ["goals.goals.id", "goals.goals.owner_id"],
            ondelete="CASCADE",
            name="fk_goal_instances_goal_owner",
        ),
        UniqueConstraint("goal_id", "local_date", name="uq_goal_instances_goal_date"),
        CheckConstraint("target_snapshot BETWEEN 1 AND 10000", name="ck_goal_instances_target"),
        CheckConstraint("unit_snapshot IN ('count', 'minutes')", name="ck_goal_instances_unit"),
        CheckConstraint("logged_total >= 0", name="ck_goal_instances_logged_nonneg"),
        Index("ix_goal_instances_owner_date", "owner_id", "local_date"),
        schema="goals",
    )

    return (goals, goal_revisions, goal_instances)
