"""SQLAlchemy metadata for S56 competition tables."""

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Column,
    Date,
    DateTime,
    ForeignKey,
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
    member_days = Table(
        "member_days",
        metadata,
        Column("id", UUID(as_uuid=True), primary_key=True),
        Column(
            "circle_id",
            UUID(as_uuid=True),
            ForeignKey("circles.circles.id", ondelete="CASCADE"),
            nullable=False,
        ),
        Column(
            "principal_id",
            UUID(as_uuid=True),
            ForeignKey("identity.principals.id", ondelete="CASCADE"),
            nullable=False,
        ),
        Column("local_date", Date, nullable=False),
        Column("win_points", Integer, nullable=False, server_default="0"),
        Column("revision", BigInteger, nullable=False, server_default="0"),
        Column("observation_revision", BigInteger, nullable=False, server_default="0"),
        Column("usage_available", Boolean, nullable=False, server_default=text("false")),
        Column("usage_points", Integer, nullable=True),
        Column("total_points", Integer, nullable=False, server_default="0"),
        Column("policy_version", Integer, nullable=False, server_default="1"),
        Column("closed_at", DateTime(timezone=True), nullable=True),
        Column("updated_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
        UniqueConstraint("circle_id", "principal_id", "local_date", name="uq_member_days_key"),
        CheckConstraint("win_points BETWEEN 0 AND 30", name="ck_member_days_win_points"),
        CheckConstraint(
            "usage_points IS NULL OR usage_points BETWEEN 0 AND 30",
            name="ck_member_days_usage_points",
        ),
        CheckConstraint("total_points BETWEEN 0 AND 60", name="ck_member_days_total_points"),
        schema="competition",
    )
    counted_attempts = Table(
        "counted_attempts",
        metadata,
        Column("id", UUID(as_uuid=True), primary_key=True),
        Column(
            "member_day_id",
            UUID(as_uuid=True),
            ForeignKey("competition.member_days.id", ondelete="CASCADE"),
            nullable=False,
        ),
        Column("slot", Integer, nullable=False),
        Column(
            "attempt_id",
            UUID(as_uuid=True),
            ForeignKey("challenges.challenge_attempts.id", ondelete="CASCADE"),
            nullable=False,
            unique=True,
        ),
        Column("outcome", Text, nullable=False),
        Column("points", Integer, nullable=False),
        UniqueConstraint("member_day_id", "slot", name="uq_counted_attempts_day_slot"),
        CheckConstraint("slot BETWEEN 1 AND 3", name="ck_counted_attempts_slot"),
        CheckConstraint("outcome IN ('passed', 'unreviewed_pass')", name="ck_counted_outcome"),
        CheckConstraint("points IN (5, 10)", name="ck_counted_points"),
        schema="competition",
    )
    credit_entries = Table(
        "credit_entries",
        metadata,
        Column("id", UUID(as_uuid=True), primary_key=True),
        Column("source_revision", BigInteger, nullable=False),
        Column(
            "member_day_id",
            UUID(as_uuid=True),
            ForeignKey("competition.member_days.id", ondelete="CASCADE"),
            nullable=False,
        ),
        Column("component", Text, nullable=False),
        Column("adjustment_key", Text, nullable=False),
        Column("delta", Integer, nullable=False),
        Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
        UniqueConstraint(
            "source_revision",
            "member_day_id",
            "component",
            "adjustment_key",
            name="uq_credit_entries_idemp",
        ),
        CheckConstraint("component IN ('win_points', 'xp')", name="ck_credit_component"),
        schema="competition",
    )
    xp_balances = Table(
        "xp_balances",
        metadata,
        Column(
            "principal_id",
            UUID(as_uuid=True),
            ForeignKey("identity.principals.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        Column("xp_total", BigInteger, nullable=False, server_default="0"),
        Column("verified_win_count", Integer, nullable=False, server_default="0"),
        Column("updated_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
        CheckConstraint("xp_total >= 0", name="ck_xp_balances_nonneg"),
        CheckConstraint("verified_win_count >= 0", name="ck_xp_verified_nonneg"),
        schema="competition",
    )
    badge_grants = Table(
        "badge_grants",
        metadata,
        Column("id", UUID(as_uuid=True), primary_key=True),
        Column(
            "principal_id",
            UUID(as_uuid=True),
            ForeignKey("identity.principals.id", ondelete="CASCADE"),
            nullable=False,
        ),
        Column("badge_code", Text, nullable=False),
        Column("granted_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
        Column("revoked_at", DateTime(timezone=True), nullable=True),
        UniqueConstraint("principal_id", "badge_code", name="uq_badge_grants_principal_code"),
        CheckConstraint(
            "badge_code IN ('first_verified_win', 'tenth_verified_win')",
            name="ck_badge_code",
        ),
        schema="competition",
    )
    return member_days, counted_attempts, credit_entries, xp_balances, badge_grants
