"""Short-lived safety admission only. No direct runtime table access."""

import os

import sqlalchemy as sa
from alembic import op

from app.core.db.runtime import metadata
from app.core.limits.schema_v1 import buckets

revision = "s07_001"
down_revision = "s06_001"


def upgrade() -> None:
    buckets(sa.MetaData(naming_convention=metadata.naming_convention)).create(op.get_bind())
    op.execute("ALTER TABLE infra.safety_limit_buckets ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE infra.safety_limit_buckets FORCE ROW LEVEL SECURITY")
    op.execute("""CREATE POLICY safety_owner ON infra.safety_limit_buckets
        TO rise_owner USING (true) WITH CHECK (true)""")
    op.execute("""
    CREATE FUNCTION infra.decision_time() RETURNS timestamptz
    LANGUAGE sql VOLATILE SET search_path=pg_catalog AS $$
      SELECT pg_catalog.clock_timestamp()
    $$""")
    op.execute("REVOKE ALL ON FUNCTION infra.decision_time() FROM PUBLIC")
    op.execute("GRANT EXECUTE ON FUNCTION infra.decision_time() TO api,worker")
    op.execute("""
    CREATE FUNCTION infra.take_safety(subject uuid, token bytea, capacity integer)
    RETURNS integer LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog AS $$
    DECLARE
      action_name text := current_setting('rise.operation',true);
      current_bucket infra.safety_limit_buckets%ROWTYPE;
      decided_at timestamptz;
    BEGIN
      IF capacity IS NULL OR capacity NOT BETWEEN 1 AND 32767
        OR subject IS NULL OR subject='00000000-0000-0000-0000-000000000000'::uuid
        OR current_setting('rise.actor',true) IS DISTINCT FROM subject::text
        OR current_setting('rise.scope',true) IS DISTINCT FROM subject::text
        OR action_name IS NULL OR action_name NOT IN ('safety.revoke','safety.exit','safety.delete')
        OR octet_length(token) IS DISTINCT FROM 32 THEN
        RAISE EXCEPTION 'invalid safety context' USING ERRCODE='42501';
      END IF;
      -- READ COMMITTED: cleanup may delete a conflicting row before we lock it.
      LOOP
        SELECT * INTO current_bucket FROM infra.safety_limit_buckets
          WHERE bucket=token AND operation=action_name FOR UPDATE;
        EXIT WHEN FOUND;
        -- An expired placeholder is private to this transaction until initialized.
        INSERT INTO infra.safety_limit_buckets(bucket,operation,hits,expires_at)
          VALUES (token,action_name,1,'-infinity')
          ON CONFLICT (bucket,operation) DO NOTHING;
      END LOOP;
      decided_at := infra.decision_time();
      IF current_bucket.expires_at <= decided_at THEN
        UPDATE infra.safety_limit_buckets SET hits=1, expires_at=decided_at+interval '60 seconds'
          WHERE bucket=token AND operation=action_name;
      ELSIF current_bucket.hits >= capacity THEN
        RETURN greatest(1,ceil(extract(epoch FROM current_bucket.expires_at-decided_at))::integer);
      ELSE
        UPDATE infra.safety_limit_buckets SET hits=hits+1
          WHERE bucket=token AND operation=action_name;
      END IF;
      RETURN 0;
    END $$""")
    op.execute("REVOKE ALL ON FUNCTION infra.take_safety(uuid,bytea,integer) FROM PUBLIC")
    op.execute("GRANT EXECUTE ON FUNCTION infra.take_safety(uuid,bytea,integer) TO api")
    op.execute("""
    CREATE FUNCTION infra.expire_safety() RETURNS void LANGUAGE sql
    SECURITY DEFINER SET search_path=pg_catalog AS $$
      WITH stale AS (
        SELECT bucket,operation FROM infra.safety_limit_buckets
        WHERE expires_at <= (SELECT infra.decision_time())
        ORDER BY expires_at LIMIT 100 FOR UPDATE SKIP LOCKED
      )
      DELETE FROM infra.safety_limit_buckets b USING stale s
      WHERE b.bucket=s.bucket AND b.operation=s.operation
    $$""")
    op.execute("REVOKE ALL ON FUNCTION infra.expire_safety() FROM PUBLIC")
    op.execute("GRANT EXECUTE ON FUNCTION infra.expire_safety() TO worker")


def downgrade() -> None:
    if os.getenv("APP_ENV") != "test":
        raise RuntimeError("disposable test database only")
    op.execute("DROP FUNCTION infra.expire_safety()")
    op.execute("DROP FUNCTION infra.take_safety(uuid,bytea,integer)")
    op.execute("DROP FUNCTION infra.decision_time()")
    op.drop_table("safety_limit_buckets", schema="infra")
