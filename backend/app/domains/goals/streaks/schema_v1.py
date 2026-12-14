"""Goals streaks schema metadata for S30 goal_days and streak_state."""

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Column,
    Date,
    DateTime,
    ForeignKeyConstraint,
    Index,
    Integer,
    MetaData,
    Table,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import UUID


def tables(metadata: MetaData) -> tuple[Table, ...]:
    goal_days = Table(
        "goal_days",
        metadata,
        Column("goal_id", UUID(as_uuid=True), primary_key=True),
        Column("owner_id", UUID(as_uuid=True), nullable=False),
        Column("local_date", Date, primary_key=True),
        Column("kept", Boolean, nullable=False),
        Column("logged_total", Integer, nullable=False),
        Column("target_snapshot", Integer, nullable=False),
        Column("revision", BigInteger, nullable=False, server_default=text("1")),
        Column("dirty", Boolean, nullable=False, server_default=text("false")),
        Column("updated_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
        ForeignKeyConstraint(
            ["goal_id", "owner_id"],
            ["goals.goals.id", "goals.goals.owner_id"],
            ondelete="CASCADE",
            name="fk_goal_days_goal_owner",
        ),
        CheckConstraint("logged_total >= 0", name="ck_goal_days_logged_nonneg"),
        CheckConstraint("target_snapshot >= 1", name="ck_goal_days_target_pos"),
        CheckConstraint("revision >= 1", name="ck_goal_days_rev_pos"),
        Index(
            "ix_goal_days_dirty",
            "goal_id",
            "local_date",
            postgresql_where=text("dirty = true"),
        ),
        schema="goals",
    )

    streak_state = Table(
        "streak_state",
        metadata,
        Column("goal_id", UUID(as_uuid=True), primary_key=True),
        Column("owner_id", UUID(as_uuid=True), nullable=False),
        Column("current_streak", Integer, nullable=False, server_default=text("0")),
        Column("last_streak_update_date", Date, nullable=True),
        Column("projection_version", BigInteger, nullable=False, server_default=text("1")),
        Column("updated_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
        ForeignKeyConstraint(
            ["goal_id", "owner_id"],
            ["goals.goals.id", "goals.goals.owner_id"],
            ondelete="CASCADE",
            name="fk_streak_state_goal_owner",
        ),
        CheckConstraint("current_streak >= 0", name="ck_streak_state_nonneg"),
        CheckConstraint("projection_version >= 1", name="ck_streak_state_ver_pos"),
        schema="goals",
    )

    return (goal_days, streak_state)
