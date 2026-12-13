"""Frozen S06 queue schema."""

import sqlalchemy as sa


def tables(m: sa.MetaData) -> list[sa.Table]:
    events = sa.Table(
        "outbox_events",
        m,
        sa.Column("event_id", sa.Uuid, primary_key=True),
        sa.Column("stream", sa.Uuid, nullable=False),
        sa.Column("seq", sa.BigInteger, nullable=False),
        sa.Column("kind", sa.String(64), nullable=False),
        sa.Column("resource_id", sa.Uuid, nullable=False),
        sa.Column("version", sa.BigInteger, nullable=False),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("stream", "seq"),
        sa.CheckConstraint(
            "seq>0 AND version>0 AND kind ~ '^[a-z][a-z0-9_.]{0,63}$'", name="event"
        ),
        sa.Index("ix_events_age", "occurred_at"),
        schema="infra",
    )
    jobs = sa.Table(
        "jobs",
        m,
        sa.Column("id", sa.Uuid, primary_key=True),
        sa.Column(
            "event_id",
            sa.Uuid,
            sa.ForeignKey("infra.outbox_events.event_id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("kind", sa.String(64), nullable=False),
        sa.Column("scope", sa.Uuid, nullable=False),
        sa.Column("due_key", sa.Uuid, nullable=False),
        sa.Column("due", sa.DateTime(timezone=True), nullable=False),
        sa.Column("state", sa.String(12), nullable=False, server_default="scheduled"),
        sa.Column("attempt", sa.Integer, nullable=False, server_default="0"),
        sa.Column("token", sa.Uuid),
        sa.Column("expires", sa.DateTime(timezone=True)),
        sa.Column("closed", sa.DateTime(timezone=True)),
        sa.UniqueConstraint("kind", "scope", "due_key"),
        sa.UniqueConstraint("kind", "event_id", name="uq_jobs_kind_event_id"),
        sa.CheckConstraint(
            """state IN ('scheduled','ready','leased','done','dead','revoked')
            AND attempt BETWEEN 0 AND 8 AND kind ~ '^[a-z][a-z0-9_.]{0,63}$'
            AND (state='leased')=(token IS NOT NULL)
            AND (state='leased')=(expires IS NOT NULL)
            AND (state IN ('done','revoked'))=(closed IS NOT NULL)""",
            name="lease",
        ),
        sa.Index("ix_jobs_due", "state", "due", "id"),
        sa.Index("ix_jobs_expiry", "expires"),
        sa.Index("ix_pending_events", "event_id", "state"),
        schema="infra",
    )
    receipts = sa.Table(
        "handler_receipts",
        m,
        sa.Column("handler", sa.String(64), primary_key=True),
        sa.Column("event_id", sa.Uuid, primary_key=True),
        sa.Column(
            "received_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.ForeignKeyConstraint(
            ["handler", "event_id"], ["infra.jobs.kind", "infra.jobs.event_id"], ondelete="CASCADE"
        ),
        schema="infra",
    )
    return [events, jobs, receipts]
