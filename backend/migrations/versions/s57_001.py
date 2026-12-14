"""S57 usage bonus and daily totals on competition.member_days."""

import sqlalchemy as sa
from alembic import op

revision = "s57_001"
down_revision = "s56_001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "member_days",
        sa.Column("observation_revision", sa.BigInteger(), nullable=False, server_default="0"),
        schema="competition",
    )
    op.add_column(
        "member_days",
        sa.Column("usage_available", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        schema="competition",
    )
    op.add_column(
        "member_days",
        sa.Column("usage_points", sa.Integer(), nullable=True),
        schema="competition",
    )
    op.add_column(
        "member_days",
        sa.Column("total_points", sa.Integer(), nullable=False, server_default="0"),
        schema="competition",
    )
    op.add_column(
        "member_days",
        sa.Column("policy_version", sa.Integer(), nullable=False, server_default="1"),
        schema="competition",
    )
    op.add_column(
        "member_days",
        sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True),
        schema="competition",
    )
    op.create_check_constraint(
        "ck_member_days_usage_points",
        "member_days",
        "usage_points IS NULL OR usage_points BETWEEN 0 AND 30",
        schema="competition",
    )
    op.create_check_constraint(
        "ck_member_days_total_points",
        "member_days",
        "total_points BETWEEN 0 AND 60",
        schema="competition",
    )


def downgrade() -> None:
    op.drop_constraint("ck_member_days_total_points", "member_days", schema="competition")
    op.drop_constraint("ck_member_days_usage_points", "member_days", schema="competition")
    for col in (
        "closed_at",
        "policy_version",
        "total_points",
        "usage_points",
        "usage_available",
        "observation_revision",
    ):
        op.drop_column("member_days", col, schema="competition")
