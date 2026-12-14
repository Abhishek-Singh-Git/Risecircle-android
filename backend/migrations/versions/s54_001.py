"""S54 archived_at and active/history indexes for challenge list cleanup."""

import sqlalchemy as sa
from alembic import op

revision = "s54_001"
down_revision = "s53_001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "challenge_attempts",
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        schema="challenges",
    )
    op.create_index(
        "ix_attempts_active_view",
        "challenge_attempts",
        ["participant_id", "deadline"],
        postgresql_where=sa.text("archived_at IS NULL"),
        schema="challenges",
    )
    op.create_index(
        "ix_attempts_history_view",
        "challenge_attempts",
        ["participant_id", "settled_at", "id"],
        postgresql_where=sa.text("archived_at IS NOT NULL"),
        schema="challenges",
    )


def downgrade() -> None:
    op.drop_index("ix_attempts_history_view", table_name="challenge_attempts", schema="challenges")
    op.drop_index("ix_attempts_active_view", table_name="challenge_attempts", schema="challenges")
    op.drop_column("challenge_attempts", "archived_at", schema="challenges")
