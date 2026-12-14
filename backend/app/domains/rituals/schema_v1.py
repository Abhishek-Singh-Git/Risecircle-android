"""SQLAlchemy metadata for S62 rituals tables."""

from sqlalchemy import (
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    MetaData,
    Table,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import UUID


def tables(metadata: MetaData) -> tuple[Table, ...]:
    rituals = Table(
        "rituals",
        metadata,
        Column("id", UUID(as_uuid=True), primary_key=True),
        Column(
            "circle_id",
            UUID(as_uuid=True),
            ForeignKey("circles.circles.id", ondelete="CASCADE"),
            nullable=False,
        ),
        Column(
            "organizer_id",
            UUID(as_uuid=True),
            ForeignKey("identity.principals.id", ondelete="CASCADE"),
            nullable=False,
        ),
        Column("title", Text, nullable=False),
        Column("preset_kind", Text, nullable=True),
        Column("organizer_zone", Text, nullable=False),
        Column("duration_minutes", Integer, nullable=False),
        Column("recurrence", Text, nullable=False),
        Column("occurrence_count", Integer, nullable=False),
        Column("status", Text, nullable=False),
        Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
        Column("canceled_at", DateTime(timezone=True), nullable=True),
        CheckConstraint("char_length(title) BETWEEN 1 AND 80", name="ck_rituals_title"),
        CheckConstraint("duration_minutes BETWEEN 5 AND 240", name="ck_rituals_duration"),
        CheckConstraint("recurrence IN ('once', 'weekly')", name="ck_rituals_recurrence"),
        CheckConstraint("occurrence_count BETWEEN 1 AND 8", name="ck_rituals_occ_count"),
        CheckConstraint("status IN ('active', 'canceled', 'completed')", name="ck_rituals_status"),
        schema="rituals",
    )
    ritual_members = Table(
        "ritual_members",
        metadata,
        Column("id", UUID(as_uuid=True), primary_key=True),
        Column(
            "ritual_id",
            UUID(as_uuid=True),
            ForeignKey("rituals.rituals.id", ondelete="CASCADE"),
            nullable=False,
        ),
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
        Column("role", Text, nullable=False),
        Column("status", Text, nullable=False),
        Column("decided_at", DateTime(timezone=True), nullable=True),
        UniqueConstraint("ritual_id", "principal_id", name="uq_ritual_members_rp"),
        CheckConstraint("role IN ('organizer', 'participant')", name="ck_ritual_members_role"),
        CheckConstraint(
            "status IN ('invited', 'accepted', 'declined', 'withdrawn')",
            name="ck_ritual_members_status",
        ),
        schema="rituals",
    )
    occurrences = Table(
        "occurrences",
        metadata,
        Column("id", UUID(as_uuid=True), primary_key=True),
        Column(
            "ritual_id",
            UUID(as_uuid=True),
            ForeignKey("rituals.rituals.id", ondelete="CASCADE"),
            nullable=False,
        ),
        Column(
            "circle_id",
            UUID(as_uuid=True),
            ForeignKey("circles.circles.id", ondelete="CASCADE"),
            nullable=False,
        ),
        Column("seq", Integer, nullable=False),
        Column("starts_at", DateTime(timezone=True), nullable=False),
        Column("ends_at", DateTime(timezone=True), nullable=False),
        Column("status", Text, nullable=False),
        UniqueConstraint("ritual_id", "starts_at", name="uq_ritual_occ_series_start"),
        CheckConstraint("seq >= 1", name="ck_ritual_occ_seq"),
        CheckConstraint("ends_at > starts_at", name="ck_ritual_occ_window"),
        CheckConstraint(
            "status IN ('scheduled', 'canceled', 'completed')", name="ck_ritual_occ_status"
        ),
        Index("ix_ritual_occ_due", "status", "starts_at"),
        schema="rituals",
    )
    checkins = Table(
        "checkins",
        metadata,
        Column("id", UUID(as_uuid=True), primary_key=True),
        Column(
            "occurrence_id",
            UUID(as_uuid=True),
            ForeignKey("rituals.occurrences.id", ondelete="CASCADE"),
            nullable=False,
        ),
        Column(
            "ritual_id",
            UUID(as_uuid=True),
            ForeignKey("rituals.rituals.id", ondelete="CASCADE"),
            nullable=False,
        ),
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
        Column("checked_in_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
        UniqueConstraint("occurrence_id", "principal_id", name="uq_ritual_checkins_om"),
        schema="rituals",
    )
    return (rituals, ritual_members, occurrences, checkins)
