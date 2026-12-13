"""Frozen S15 profile & civil-time tables."""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


def tables(metadata: sa.MetaData) -> tuple[sa.Table, sa.Table, sa.Table]:
    zone_periods = sa.Table(
        "zone_periods",
        metadata,
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "principal_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("identity.principals.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("zone", sa.String(64), nullable=False),
        sa.Column("effective_from", sa.DateTime(timezone=True), nullable=False),
        sa.Column("effective_to", sa.DateTime(timezone=True), nullable=True),
        sa.Column("week_key", sa.String(10), nullable=False),
        sa.Column(
            "travel_gap_days", sa.SmallInteger(), nullable=False, server_default=sa.text("0")
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("transaction_timestamp()"),
        ),
        sa.UniqueConstraint("principal_id", "effective_from", name="uq_zone_periods_start"),
        sa.CheckConstraint(
            "effective_to IS NULL OR effective_to > effective_from",
            name="ck_zone_periods_window",
        ),
        sa.CheckConstraint("travel_gap_days >= 0", name="ck_zone_periods_gap"),
        sa.Index(
            "ix_zone_periods_one_open",
            "principal_id",
            unique=True,
            postgresql_where=sa.text("effective_to IS NULL"),
        ),
        sa.Index("ix_zone_periods_principal_from", "principal_id", "effective_from"),
        schema="profile",
    )

    day_boundaries = sa.Table(
        "day_boundaries",
        metadata,
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "principal_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("identity.principals.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("local_date", sa.Date(), nullable=False),
        sa.Column("zone", sa.String(64), nullable=False),
        sa.Column("start_utc", sa.DateTime(timezone=True), nullable=False),
        sa.Column("end_utc", sa.DateTime(timezone=True), nullable=False),
        sa.Column("next_due_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("state", sa.String(16), nullable=False, server_default=sa.text("'pending'")),
        sa.Column("processed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("transaction_timestamp()"),
        ),
        sa.UniqueConstraint("principal_id", "local_date", name="uq_day_boundaries_principal_date"),
        sa.CheckConstraint("end_utc > start_utc", name="ck_day_boundaries_window"),
        sa.CheckConstraint(
            "state IN ('pending', 'processed', 'frozen')",
            name="ck_day_boundaries_state",
        ),
        sa.Index("ix_day_boundaries_next_due", "state", "next_due_at"),
        schema="profile",
    )

    week_zone_snapshots = sa.Table(
        "week_zone_snapshots",
        metadata,
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "principal_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("identity.principals.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("week_key", sa.String(10), nullable=False),
        sa.Column("zone", sa.String(64), nullable=False),
        sa.Column("week_start_utc", sa.DateTime(timezone=True), nullable=False),
        sa.Column("week_end_utc", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("transaction_timestamp()"),
        ),
        sa.UniqueConstraint(
            "principal_id", "week_key", name="uq_week_zone_snapshots_principal_week"
        ),
        sa.CheckConstraint("week_end_utc > week_start_utc", name="ck_week_snapshots_window"),
        schema="profile",
    )

    return zone_periods, day_boundaries, week_zone_snapshots
