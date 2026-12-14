"""Challenges schema metadata for S44 challenges, challenge_attempts, and attempt_history."""

from sqlalchemy import (
    BigInteger,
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
from sqlalchemy.dialects.postgresql import JSONB, UUID


def tables(metadata: MetaData) -> tuple[Table, ...]:
    challenges = Table(
        "challenges",
        metadata,
        Column("id", UUID(as_uuid=True), primary_key=True),
        Column(
            "circle_id",
            UUID(as_uuid=True),
            ForeignKey("circles.circles.id", ondelete="CASCADE"),
            nullable=False,
        ),
        Column(
            "creator_id",
            UUID(as_uuid=True),
            ForeignKey("identity.principals.id", ondelete="CASCADE"),
            nullable=False,
        ),
        Column("conditions", Text, nullable=False),
        Column("stakes_text", Text, nullable=True),
        Column("deadline", DateTime(timezone=True), nullable=False),
        Column("mode", Text, nullable=False),
        Column("log_rule", JSONB, nullable=True),
        Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
        CheckConstraint("char_length(conditions) BETWEEN 1 AND 500", name="ck_challenges_cond"),
        CheckConstraint(
            "stakes_text IS NULL OR char_length(stakes_text) <= 140",
            name="ck_challenges_stakes_len",
        ),
        CheckConstraint("mode IN ('log_rule', 'manual_proof')", name="ck_challenges_mode"),
        CheckConstraint(
            "(mode = 'log_rule' AND log_rule IS NOT NULL) OR "
            "(mode = 'manual_proof' AND log_rule IS NULL)",
            name="ck_challenges_mode_rule",
        ),
        Index("ix_challenges_reviewer", "creator_id", "deadline"),
        schema="challenges",
    )

    challenge_attempts = Table(
        "challenge_attempts",
        metadata,
        Column("id", UUID(as_uuid=True), primary_key=True),
        Column(
            "challenge_id",
            UUID(as_uuid=True),
            ForeignKey("challenges.challenges.id", ondelete="CASCADE"),
            nullable=False,
        ),
        Column(
            "circle_id",
            UUID(as_uuid=True),
            ForeignKey("circles.circles.id", ondelete="CASCADE"),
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
        Column("mode", Text, nullable=False),
        Column("state", Text, nullable=False, server_default="invited"),
        Column("version", BigInteger, nullable=False, server_default="1"),
        Column(
            "bound_goal_id",
            UUID(as_uuid=True),
            ForeignKey("goals.goals.id", ondelete="SET NULL"),
            nullable=True,
        ),
        Column("locked_unit", Text, nullable=True),
        Column("locked_target_amount", Integer, nullable=True),
        Column("deadline", DateTime(timezone=True), nullable=False),
        Column("decided_at", DateTime(timezone=True), nullable=True),
        Column("settled_at", DateTime(timezone=True), nullable=True),
        Column("archived_at", DateTime(timezone=True), nullable=True),
        Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
        UniqueConstraint(
            "challenge_id", "participant_id", name="uq_attempts_challenge_participant"
        ),
        CheckConstraint("participant_id <> reviewer_id", name="ck_attempts_no_self_review"),
        CheckConstraint(
            "state IN ("
            "'invited', 'accepted', 'declined', 'submitted', 'waiting_review', "
            "'passed', 'unreviewed_pass', 'failed', 'expired', 'voided'"
            ")",
            name="ck_attempts_state",
        ),
        CheckConstraint(
            "bound_goal_id IS NULL OR mode = 'log_rule'",
            name="ck_attempts_goal_mode",
        ),
        Index("ix_attempts_participant_state_dl", "participant_id", "state", "deadline"),
        Index("ix_attempts_reviewer_state", "reviewer_id", "state"),
        Index(
            "ix_attempts_active_view",
            "participant_id",
            "deadline",
            postgresql_where=text("archived_at IS NULL"),
        ),
        Index(
            "ix_attempts_history_view",
            "participant_id",
            "settled_at",
            "id",
            postgresql_where=text("archived_at IS NOT NULL"),
        ),
        schema="challenges",
    )

    attempt_history = Table(
        "attempt_history",
        metadata,
        Column("id", UUID(as_uuid=True), primary_key=True),
        Column(
            "attempt_id",
            UUID(as_uuid=True),
            ForeignKey("challenges.challenge_attempts.id", ondelete="CASCADE"),
            nullable=False,
        ),
        Column("version", BigInteger, nullable=False),
        Column("from_state", Text, nullable=False),
        Column("to_state", Text, nullable=False),
        Column("event_name", Text, nullable=False),
        Column("actor_id", UUID(as_uuid=True), nullable=True),
        Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
        UniqueConstraint("attempt_id", "version", name="uq_attempt_history_attempt_ver"),
        schema="challenges",
    )

    submissions = Table(
        "submissions",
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
            "asset_id",
            UUID(as_uuid=True),
            ForeignKey("media.media_assets.id", ondelete="RESTRICT"),
            nullable=False,
            unique=True,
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
        Column("submitted_at", DateTime(timezone=True), nullable=False),
        Column("review_due_at", DateTime(timezone=True), nullable=False),
        Column("resolved_at", DateTime(timezone=True), nullable=True),
        CheckConstraint(
            "review_due_at = submitted_at + interval '12 hours'",
            name="ck_submissions_12h_due",
        ),
        Index(
            "ix_submissions_waiting_due",
            "review_due_at",
            postgresql_where=text("resolved_at IS NULL"),
        ),
        schema="challenges",
    )

    attempt_results = Table(
        "attempt_results",
        metadata,
        Column(
            "attempt_id",
            UUID(as_uuid=True),
            ForeignKey("challenges.challenge_attempts.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        Column("outcome", Text, nullable=False),
        Column("reason", Text, nullable=False),
        Column("source", Text, nullable=False),
        Column("revision", BigInteger, nullable=False, server_default="1"),
        Column("qualification_date", Date, nullable=True),
        Column("resolved_at", DateTime(timezone=True), nullable=False),
        CheckConstraint(
            "outcome IN ('passed', 'unreviewed_pass', 'failed', 'voided')",
            name="ck_attempt_results_outcome",
        ),
        CheckConstraint(
            "source IN ('human_review', 'review_timeout', 'log_rule', "
            "'system_void', 'appeal_reversal')",
            name="ck_attempt_results_source",
        ),
        schema="challenges",
    )
    result_revisions = Table(
        "result_revisions",
        metadata,
        Column("id", UUID(as_uuid=True), primary_key=True),
        Column(
            "attempt_id",
            UUID(as_uuid=True),
            ForeignKey("challenges.challenge_attempts.id", ondelete="CASCADE"),
            nullable=False,
        ),
        Column("revision", BigInteger, nullable=False),
        Column("outcome", Text, nullable=False),
        Column("reason", Text, nullable=False),
        Column("source", Text, nullable=False),
        Column("actor_id", UUID(as_uuid=True), nullable=True),
        Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
        UniqueConstraint("attempt_id", "revision", name="uq_result_revisions_attempt_rev"),
        CheckConstraint(
            "outcome IN ('passed', 'unreviewed_pass', 'failed', 'voided')",
            name="ck_result_revisions_outcome",
        ),
        schema="challenges",
    )
    log_evidence = Table(
        "log_evidence",
        metadata,
        Column("id", UUID(as_uuid=True), primary_key=True),
        Column(
            "attempt_id",
            UUID(as_uuid=True),
            ForeignKey("challenges.challenge_attempts.id", ondelete="CASCADE"),
            nullable=False,
        ),
        Column(
            "owner_id",
            UUID(as_uuid=True),
            ForeignKey("identity.principals.id", ondelete="CASCADE"),
            nullable=False,
        ),
        Column(
            "log_id",
            UUID(as_uuid=True),
            ForeignKey("activity.activity_logs.id", ondelete="CASCADE"),
            nullable=False,
        ),
        Column("log_version", BigInteger, nullable=False),
        Column("local_date", Date, nullable=False),
        Column("amount", Integer, nullable=False),
        Column("status", Text, nullable=False),
        Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
        Column("released_at", DateTime(timezone=True), nullable=True),
        CheckConstraint("status IN ('consumed', 'released')", name="ck_log_evidence_status"),
        Index(
            "uq_log_evidence_live_log",
            "log_id",
            unique=True,
            postgresql_where=text("status = 'consumed'"),
        ),
        Index("ix_log_evidence_owner_date", "owner_id", "local_date"),
        schema="challenges",
    )

    return (
        challenges,
        challenge_attempts,
        attempt_history,
        submissions,
        attempt_results,
        result_revisions,
        log_evidence,
    )
