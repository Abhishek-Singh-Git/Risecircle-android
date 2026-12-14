"""S40 timeout_queue with partial unique waiting(doer, app) and FORCE RLS."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "s40_001"
down_revision = "s39_001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "timeout_queue",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("request_key", postgresql.UUID(as_uuid=True), nullable=False, unique=True),
        sa.Column(
            "circle_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("circles.circles.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "contract_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("consent.contracts.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "episode_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("interventions.episodes.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "doer_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("identity.principals.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "helper_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("identity.principals.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("app_package", sa.Text(), nullable=False),
        sa.Column("contract_version", sa.BigInteger(), nullable=False),
        sa.Column("duration_seconds", sa.Integer(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False, server_default="waiting"),
        sa.Column("cancel_reason", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("promoted_lease_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.CheckConstraint("duration_seconds BETWEEN 60 AND 1800", name="ck_timeout_queue_dur"),
        sa.CheckConstraint("expires_at > created_at", name="ck_timeout_queue_ttl"),
        sa.CheckConstraint(
            "status IN ('waiting', 'promoted', 'cancelled', 'expired', 'denied')",
            name="ck_timeout_queue_status",
        ),
        schema="timeouts",
    )
    op.create_index(
        "ix_timeout_queue_waiting_doer_app",
        "timeout_queue",
        ["doer_id", "app_package"],
        unique=True,
        postgresql_where=sa.text("status = 'waiting'"),
        schema="timeouts",
    )
    op.create_index("ix_timeout_queue_fifo", "timeout_queue", ["created_at", "id"], schema="timeouts")
    op.create_index("ix_timeout_queue_due", "timeout_queue", ["expires_at"], schema="timeouts")

    op.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON timeouts.timeout_queue TO api, worker")
    op.execute("ALTER TABLE timeouts.timeout_queue ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE timeouts.timeout_queue FORCE ROW LEVEL SECURITY")
    op.execute(
        "CREATE POLICY timeouts_queue_worker ON timeouts.timeout_queue "
        "FOR ALL USING (current_setting('rise.scope', true) LIKE 'worker:%') "
        "WITH CHECK (current_setting('rise.scope', true) LIKE 'worker:%')"
    )
    op.execute(
        "CREATE POLICY timeouts_queue_party_read ON timeouts.timeout_queue FOR SELECT "
        "USING (doer_id = NULLIF(current_setting('rise.actor', true), '')::uuid "
        "OR helper_id = NULLIF(current_setting('rise.actor', true), '')::uuid)"
    )
    op.execute(
        "CREATE POLICY timeouts_queue_helper_insert ON timeouts.timeout_queue FOR INSERT "
        "WITH CHECK (helper_id = NULLIF(current_setting('rise.actor', true), '')::uuid)"
    )
    op.execute(
        "CREATE POLICY timeouts_queue_party_update ON timeouts.timeout_queue FOR UPDATE "
        "USING (doer_id = NULLIF(current_setting('rise.actor', true), '')::uuid "
        "OR helper_id = NULLIF(current_setting('rise.actor', true), '')::uuid) "
        "WITH CHECK (doer_id = NULLIF(current_setting('rise.actor', true), '')::uuid "
        "OR helper_id = NULLIF(current_setting('rise.actor', true), '')::uuid)"
    )


def downgrade() -> None:
    op.drop_table("timeout_queue", schema="timeouts")
