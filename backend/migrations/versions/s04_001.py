"""Create the infrastructure namespace. No domain tables."""

import os

from alembic import op

revision = "s04_001"
down_revision = None


def upgrade() -> None:
    op.execute("CREATE SCHEMA infra AUTHORIZATION rise_owner")
    op.execute("REVOKE ALL ON SCHEMA infra FROM PUBLIC")
    op.execute("GRANT USAGE ON SCHEMA infra TO api, worker, restricted_admin")


def downgrade() -> None:
    if os.getenv("APP_ENV") != "test":
        raise RuntimeError("disposable test database only")
    op.execute("DROP SCHEMA infra RESTRICT")
