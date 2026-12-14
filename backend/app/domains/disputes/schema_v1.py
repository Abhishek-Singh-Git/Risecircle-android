"""SQLAlchemy metadata for S53 disputes tables."""

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    MetaData,
    Table,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import UUID


def tables(metadata: MetaData) -> tuple[Table, ...]:
    disputes = Table(
        "disputes",
        metadata,
        Column("id", UUID(as_uuid=True), primary_key=True),
        Column(
            "attempt_id",
            UUID(as_uuid=True),
            ForeignKey("challenges.challenge_attempts.id", ondelete="CASCADE"),
            nullable=False,
            unique=True,
        ),
        Column(
            "opened_by",
            UUID(as_uuid=True),
            ForeignKey("identity.principals.id", ondelete="CASCADE"),
            nullable=False,
        ),
        Column(
            "participant_id",
            UUID(as_uuid=True),
            ForeignKey("identity.principals.id", ondelete="CASCADE"),
            nullable=False,
        ),
        Column(
            "reviewer_id",
            UUID(as_uuid=True),
            ForeignKey("identity.principals.id", ondelete="CASCADE"),
            nullable=False,
        ),
        Column("initial_outcome", Text, nullable=False),
        Column("status", Text, nullable=False, server_default="open"),
        Column("version", BigInteger, nullable=False, server_default="1"),
        Column("statement_due_at", DateTime(timezone=True), nullable=False),
        Column("review_target_at", DateTime(timezone=True), nullable=False),
        Column("opened_at", DateTime(timezone=True), nullable=False),
        Column("closed_at", DateTime(timezone=True), nullable=True),
        CheckConstraint(
            "initial_outcome IN ('passed', 'unreviewed_pass', 'failed')",
            name="ck_disputes_initial_outcome",
        ),
        CheckConstraint(
            "status IN ('open', 'assigned', 'upheld', 'reversed', 'insufficient')",
            name="ck_disputes_status",
        ),
        schema="disputes",
    )
    case_assignments = Table(
        "case_assignments",
        metadata,
        Column(
            "case_id",
            UUID(as_uuid=True),
            ForeignKey("disputes.disputes.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        Column(
            "admin_id",
            UUID(as_uuid=True),
            ForeignKey("admin.admin_principals.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        Column("assigned_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
        schema="disputes",
    )
    statements = Table(
        "statements",
        metadata,
        Column("id", UUID(as_uuid=True), primary_key=True),
        Column(
            "case_id",
            UUID(as_uuid=True),
            ForeignKey("disputes.disputes.id", ondelete="CASCADE"),
            nullable=False,
        ),
        Column(
            "party_id",
            UUID(as_uuid=True),
            ForeignKey("identity.principals.id", ondelete="CASCADE"),
            nullable=False,
        ),
        Column("role", Text, nullable=False),
        Column("body", Text, nullable=False),
        Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
        Column("updated_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
        UniqueConstraint("case_id", "party_id", name="uq_disputes_statements_case_party"),
        CheckConstraint("role IN ('appellant', 'respondent')", name="ck_statements_role"),
        CheckConstraint("char_length(body) BETWEEN 1 AND 1000", name="ck_statements_len"),
        schema="disputes",
    )
    case_decisions = Table(
        "case_decisions",
        metadata,
        Column(
            "case_id",
            UUID(as_uuid=True),
            ForeignKey("disputes.disputes.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        Column(
            "admin_id",
            UUID(as_uuid=True),
            ForeignKey("admin.admin_principals.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        Column("decision", Text, nullable=False),
        Column("rationale", Text, nullable=False),
        Column("resulting_outcome", Text, nullable=False),
        Column("decided_at", DateTime(timezone=True), nullable=False),
        CheckConstraint(
            "decision IN ('upheld', 'reversed', 'insufficient')",
            name="ck_case_decisions_decision",
        ),
        CheckConstraint(
            "char_length(rationale) BETWEEN 1 AND 1000",
            name="ck_case_decisions_rationale",
        ),
        CheckConstraint(
            "resulting_outcome IN ('passed', 'unreviewed_pass', 'failed')",
            name="ck_case_decisions_outcome",
        ),
        schema="disputes",
    )
    return disputes, case_assignments, statements, case_decisions
