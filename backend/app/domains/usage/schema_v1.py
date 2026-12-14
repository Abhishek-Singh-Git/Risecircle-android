"""Usage schema metadata for S36 isolated sources, days, app projections, and signals."""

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
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import UUID


def tables(metadata: MetaData) -> tuple[Table, ...]:
    usage_sources = Table(
        "usage_sources",
        metadata,
        Column("id", UUID(as_uuid=True), primary_key=True),
        Column(
            "owner_id",
            UUID(as_uuid=True),
            ForeignKey("identity.principals.id", ondelete="CASCADE"),
            nullable=False,
        ),
        Column("device_generation", Text, nullable=False),
        Column("is_designated", Boolean, nullable=False, server_default=text("true")),
        Column("enrolled_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
        Column("withdrawn_at", DateTime(timezone=True), nullable=True),
        Column("rebind_after_local_date", Date, nullable=True),
        Column("is_test_only", Boolean, nullable=False, server_default=text("true")),
        Column("purge_after", DateTime(timezone=True), nullable=False),
        UniqueConstraint("owner_id", "device_generation", name="uq_usage_sources_owner_gen"),
        schema="usage",
    )

    usage_days = Table(
        "usage_days",
        metadata,
        Column("id", UUID(as_uuid=True), primary_key=True),
        Column(
            "owner_id",
            UUID(as_uuid=True),
            ForeignKey("identity.principals.id", ondelete="CASCADE"),
            nullable=False,
        ),
        Column(
            "source_id",
            UUID(as_uuid=True),
            ForeignKey("usage.usage_sources.id", ondelete="CASCADE"),
            nullable=False,
        ),
        Column("device_generation", Text, nullable=False),
        Column("local_date", Date, nullable=False),
        Column("revision", BigInteger, nullable=False),
        Column("observed_seconds", Integer, nullable=True),
        Column("coverage", Text, nullable=False),
        Column("as_of", DateTime(timezone=True), nullable=False),
        Column("is_closed_day", Boolean, nullable=False, server_default=text("false")),
        Column("is_self_reported", Boolean, nullable=False, server_default=text("true")),
        Column("has_anomaly", Boolean, nullable=False, server_default=text("false")),
        Column("is_test_only", Boolean, nullable=False, server_default=text("true")),
        Column("purge_after", DateTime(timezone=True), nullable=False),
        UniqueConstraint(
            "owner_id", "device_generation", "local_date", name="uq_usage_days_owner_gen_day"
        ),
        CheckConstraint("revision >= 1", name="ck_usage_days_revision_pos"),
        CheckConstraint(
            "observed_seconds IS NULL OR observed_seconds >= 0", name="ck_usage_days_obs_nonneg"
        ),
        CheckConstraint(
            "coverage IN ('COMPLETE', 'PARTIAL', 'UNKNOWN', 'DENIED')",
            name="ck_usage_days_coverage",
        ),
        Index("ix_usage_days_owner_date", "owner_id", "local_date"),
        schema="usage",
    )

    app_usage = Table(
        "app_usage",
        metadata,
        Column("id", UUID(as_uuid=True), primary_key=True),
        Column(
            "usage_day_id",
            UUID(as_uuid=True),
            ForeignKey("usage.usage_days.id", ondelete="CASCADE"),
            nullable=False,
        ),
        Column(
            "owner_id",
            UUID(as_uuid=True),
            ForeignKey("identity.principals.id", ondelete="CASCADE"),
            nullable=False,
        ),
        Column("app_package", Text, nullable=False),
        Column("observed_seconds", Integer, nullable=False),
        Column("last_used_at", DateTime(timezone=True), nullable=True),
        Column("purge_after", DateTime(timezone=True), nullable=False),
        UniqueConstraint("usage_day_id", "app_package", name="uq_app_usage_day_pkg"),
        CheckConstraint("observed_seconds >= 0", name="ck_app_usage_obs_nonneg"),
        schema="usage",
    )

    activity_signals = Table(
        "activity_signals",
        metadata,
        Column(
            "usage_day_id",
            UUID(as_uuid=True),
            ForeignKey("usage.usage_days.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        Column(
            "owner_id",
            UUID(as_uuid=True),
            ForeignKey("identity.principals.id", ondelete="CASCADE"),
            nullable=False,
        ),
        Column("last_foreground_at", DateTime(timezone=True), nullable=True),
        Column("last_keyguard_hidden_at", DateTime(timezone=True), nullable=True),
        Column("last_screen_interactive_at", DateTime(timezone=True), nullable=True),
        Column("purge_after", DateTime(timezone=True), nullable=False),
        schema="usage",
    )

    return usage_sources, usage_days, app_usage, activity_signals
