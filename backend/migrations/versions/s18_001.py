"""Circles, membership_periods, join_requests, deferred leader invariant, and routines."""

import os

import sqlalchemy as sa
from alembic import op

from app.domains.circles.schema_v1 import tables as circle_tables

revision = "s18_001"
down_revision = "s17_001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("CREATE SCHEMA circles")
    op.execute("REVOKE ALL ON SCHEMA circles FROM PUBLIC")
    op.execute("GRANT USAGE ON SCHEMA circles TO api, worker")

    meta = sa.MetaData()
    created = circle_tables(meta)
    meta.create_all(op.get_bind())

    for table in created:
        op.execute(f"ALTER TABLE circles.{table.name} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE circles.{table.name} FORCE ROW LEVEL SECURITY")
        op.execute(f"REVOKE ALL ON circles.{table.name} FROM PUBLIC, api, worker, restricted_admin")
        op.execute(
            f"CREATE POLICY {table.name}_owner ON circles.{table.name} "
            "FOR ALL TO rise_owner USING (true) WITH CHECK (true)"
        )

    op.execute("""CREATE FUNCTION circles.check_leader_membership()
    RETURNS trigger
    LANGUAGE plpgsql
    SECURITY DEFINER
    SET search_path = pg_catalog, circles
    AS $$
    BEGIN
      IF NEW.state = 'active' THEN
        IF NOT EXISTS (
          SELECT 1
            FROM circles.membership_periods mp
           WHERE mp.circle_id = NEW.id
             AND mp.principal_id = NEW.leader_id
             AND mp.role = 'leader'
             AND mp.ended_at IS NULL
        ) THEN
          RAISE EXCEPTION 'active circle leader must hold live leader membership';
        END IF;
      END IF;
      RETURN NULL;
    END;
    $$""")

    op.execute("""CREATE CONSTRAINT TRIGGER trg_circles_leader_membership
    AFTER INSERT OR UPDATE OF leader_id, state ON circles.circles
    DEFERRABLE INITIALLY DEFERRED
    FOR EACH ROW EXECUTE FUNCTION circles.check_leader_membership()""")

    op.execute("""CREATE FUNCTION circles.create_circle(
      p_cid uuid,
      p_mid uuid,
      p_actor uuid,
      p_display text,
      p_norm text,
      p_cap smallint,
      p_hash text
    )
    RETURNS TABLE(created_id uuid, conflict boolean)
    LANGUAGE plpgsql
    SECURITY DEFINER
    SET search_path = pg_catalog, circles
    AS $$
    DECLARE
      now_at timestamptz := clock_timestamp();
    BEGIN
      IF EXISTS (SELECT 1 FROM circles.circles c WHERE c.name_normalized = p_norm) THEN
        RETURN QUERY SELECT NULL::uuid, true;
        RETURN;
      END IF;
      INSERT INTO circles.circles(
        id, name_display, name_normalized, capacity, invite_secret_hash,
        invite_generation, leader_id, state, version, created_at, updated_at
      ) VALUES (
        p_cid, p_display, p_norm, p_cap, p_hash, 1, p_actor, 'active', 1, now_at, now_at
      );
      INSERT INTO circles.membership_periods(
        id, circle_id, principal_id, role, joined_at, ended_at, end_reason
      ) VALUES (
        p_mid, p_cid, p_actor, 'leader', now_at, NULL, NULL
      );
      RETURN QUERY SELECT p_cid, false;
    EXCEPTION
      WHEN unique_violation THEN
        RETURN QUERY SELECT NULL::uuid, true;
    END;
    $$""")

    op.execute("""CREATE FUNCTION circles.list_circles_for_member(p_actor uuid)
    RETURNS TABLE(
      id uuid,
      name_display text,
      capacity smallint,
      invite_generation bigint,
      leader_id uuid,
      role text,
      member_count bigint,
      version bigint,
      created_at timestamptz
    )
    LANGUAGE sql
    SECURITY DEFINER
    SET search_path = pg_catalog, circles
    AS $$
      SELECT c.id, c.name_display, c.capacity, c.invite_generation, c.leader_id,
             mp.role,
             (
               SELECT count(*)
                 FROM circles.membership_periods m2
                WHERE m2.circle_id = c.id AND m2.ended_at IS NULL
             ) AS member_count,
             c.version, c.created_at
        FROM circles.circles c
        JOIN circles.membership_periods mp ON mp.circle_id = c.id
       WHERE mp.principal_id = p_actor
         AND mp.ended_at IS NULL
         AND c.state = 'active'
       ORDER BY c.created_at DESC, c.id ASC;
    $$""")

    op.execute("""CREATE FUNCTION circles.get_circle_for_member(p_cid uuid, p_actor uuid)
    RETURNS TABLE(
      id uuid,
      name_display text,
      capacity smallint,
      invite_generation bigint,
      leader_id uuid,
      role text,
      member_count bigint,
      version bigint,
      created_at timestamptz
    )
    LANGUAGE sql
    SECURITY DEFINER
    SET search_path = pg_catalog, circles
    AS $$
      SELECT c.id, c.name_display, c.capacity, c.invite_generation, c.leader_id,
             mp.role,
             (
               SELECT count(*)
                 FROM circles.membership_periods m2
                WHERE m2.circle_id = c.id AND m2.ended_at IS NULL
             ) AS member_count,
             c.version, c.created_at
        FROM circles.circles c
        JOIN circles.membership_periods mp ON mp.circle_id = c.id
       WHERE c.id = p_cid
         AND mp.principal_id = p_actor
         AND mp.ended_at IS NULL
         AND c.state = 'active';
    $$""")

    op.execute("""CREATE FUNCTION circles.lookup_for_join(p_norm text, p_actor uuid)
    RETURNS TABLE(
      circle_id uuid,
      invite_secret_hash text,
      invite_generation bigint,
      leader_id uuid,
      already_member boolean,
      blocked boolean
    )
    LANGUAGE sql
    SECURITY DEFINER
    SET search_path = pg_catalog, circles, safety
    AS $$
      SELECT c.id,
             c.invite_secret_hash,
             c.invite_generation,
             c.leader_id,
             EXISTS (
               SELECT 1
                 FROM circles.membership_periods mp
                WHERE mp.circle_id = c.id
                  AND mp.principal_id = p_actor
                  AND mp.ended_at IS NULL
             ) AS already_member,
             safety.is_blocked(p_actor, c.leader_id) AS blocked
        FROM circles.circles c
       WHERE c.name_normalized = p_norm
         AND c.state = 'active';
    $$""")

    op.execute("""CREATE FUNCTION circles.create_join_request(
      p_rid uuid,
      p_cid uuid,
      p_actor uuid,
      p_gen bigint
    )
    RETURNS TABLE(request_id uuid, conflict boolean)
    LANGUAGE plpgsql
    SECURITY DEFINER
    SET search_path = pg_catalog, circles
    AS $$
    DECLARE
      now_at timestamptz := clock_timestamp();
    BEGIN
      UPDATE circles.join_requests jr
         SET status = 'expired',
             decided_at = now_at
       WHERE jr.circle_id = p_cid
         AND jr.requester_id = p_actor
         AND jr.status = 'pending'
         AND jr.expires_at <= now_at;

      INSERT INTO circles.join_requests(
        id, circle_id, requester_id, invite_generation, status, expires_at, created_at, decided_at
      ) VALUES (
        p_rid, p_cid, p_actor, p_gen, 'pending', now_at + interval '7 days', now_at, NULL
      );
      RETURN QUERY SELECT p_rid, false;
    EXCEPTION
      WHEN unique_violation THEN
        RETURN QUERY SELECT NULL::uuid, true;
    END;
    $$""")

    op.execute("""CREATE FUNCTION circles.get_own_join_request(p_rid uuid, p_actor uuid)
    RETURNS TABLE(
      id uuid,
      circle_id uuid,
      status text,
      invite_generation bigint,
      expires_at timestamptz,
      created_at timestamptz
    )
    LANGUAGE sql
    SECURITY DEFINER
    SET search_path = pg_catalog, circles
    AS $$
      SELECT jr.id, jr.circle_id, jr.status, jr.invite_generation, jr.expires_at, jr.created_at
        FROM circles.join_requests jr
       WHERE jr.id = p_rid
         AND jr.requester_id = p_actor;
    $$""")

    op.execute("""CREATE FUNCTION circles.list_own_join_requests(p_actor uuid)
    RETURNS TABLE(
      id uuid,
      circle_id uuid,
      status text,
      invite_generation bigint,
      expires_at timestamptz,
      created_at timestamptz
    )
    LANGUAGE sql
    SECURITY DEFINER
    SET search_path = pg_catalog, circles
    AS $$
      SELECT jr.id, jr.circle_id, jr.status, jr.invite_generation, jr.expires_at, jr.created_at
        FROM circles.join_requests jr
       WHERE jr.requester_id = p_actor
         AND jr.status = 'pending'
         AND jr.expires_at > clock_timestamp()
       ORDER BY jr.created_at DESC, jr.id ASC;
    $$""")

    op.execute("""CREATE FUNCTION circles.withdraw_join_request(p_rid uuid, p_actor uuid)
    RETURNS boolean
    LANGUAGE plpgsql
    SECURITY DEFINER
    SET search_path = pg_catalog, circles
    AS $$
    BEGIN
      UPDATE circles.join_requests jr
         SET status = 'withdrawn',
             decided_at = clock_timestamp()
       WHERE jr.id = p_rid
         AND jr.requester_id = p_actor
         AND jr.status = 'pending'
         AND jr.expires_at > clock_timestamp();
      RETURN FOUND;
    END;
    $$""")

    op.execute("""CREATE FUNCTION circles.rotate_invite_secret(
      p_cid uuid,
      p_actor uuid,
      p_hash text
    )
    RETURNS TABLE(
      updated boolean,
      invite_generation bigint,
      version bigint,
      cancelled_requests integer
    )
    LANGUAGE plpgsql
    SECURITY DEFINER
    SET search_path = pg_catalog, circles
    AS $$
    DECLARE
      now_at timestamptz := clock_timestamp();
      new_gen bigint;
      new_ver bigint;
      cancelled integer := 0;
    BEGIN
      UPDATE circles.circles c
         SET invite_secret_hash = p_hash,
             invite_generation = c.invite_generation + 1,
             version = c.version + 1,
             updated_at = now_at
       WHERE c.id = p_cid
         AND c.leader_id = p_actor
         AND c.state = 'active'
      RETURNING c.invite_generation, c.version INTO new_gen, new_ver;
      IF NOT FOUND THEN
        RETURN QUERY SELECT false, NULL::bigint, NULL::bigint, 0;
        RETURN;
      END IF;
      WITH done AS (
        UPDATE circles.join_requests jr
           SET status = 'cancelled_rotation',
               decided_at = now_at
         WHERE jr.circle_id = p_cid
           AND jr.status = 'pending'
        RETURNING jr.id
      )
      SELECT count(*)::integer INTO cancelled FROM done;
      RETURN QUERY SELECT true, new_gen, new_ver, cancelled;
    END;
    $$""")

    for fn in (
        "create_circle(uuid,uuid,uuid,text,text,smallint,text)",
        "list_circles_for_member(uuid)",
        "get_circle_for_member(uuid,uuid)",
        "lookup_for_join(text,uuid)",
        "create_join_request(uuid,uuid,uuid,bigint)",
        "get_own_join_request(uuid,uuid)",
        "list_own_join_requests(uuid)",
        "withdraw_join_request(uuid,uuid)",
        "rotate_invite_secret(uuid,uuid,text)",
    ):
        op.execute(f"REVOKE ALL ON FUNCTION circles.{fn} FROM PUBLIC")
        op.execute(f"GRANT EXECUTE ON FUNCTION circles.{fn} TO api")


def downgrade() -> None:
    if os.getenv("APP_ENV") != "test":
        raise RuntimeError("disposable test database only")
    for fn in (
        "rotate_invite_secret(uuid,uuid,text)",
        "withdraw_join_request(uuid,uuid)",
        "list_own_join_requests(uuid)",
        "get_own_join_request(uuid,uuid)",
        "create_join_request(uuid,uuid,uuid,bigint)",
        "lookup_for_join(text,uuid)",
        "get_circle_for_member(uuid,uuid)",
        "list_circles_for_member(uuid)",
        "create_circle(uuid,uuid,uuid,text,text,smallint,text)",
    ):
        op.execute(f"DROP FUNCTION circles.{fn}")
    op.execute("DROP TRIGGER trg_circles_leader_membership ON circles.circles")
    op.execute("DROP FUNCTION circles.check_leader_membership()")
    for name in ("join_requests", "membership_periods", "circles"):
        op.drop_table(name, schema="circles")
    op.execute("DROP SCHEMA circles")
