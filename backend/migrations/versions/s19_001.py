"""Ownership offers, DB-enforced capacity guard, and serialized admission/exit/transfer."""

import os

import sqlalchemy as sa
from alembic import op

from app.domains.circles.membership.schema_v1 import tables as ownership_tables
from app.domains.circles.schema_v1 import tables as circle_tables

revision = "s19_001"
down_revision = "s18_001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    meta = sa.MetaData()
    circle_tables(meta)
    created = ownership_tables(meta)
    meta.create_all(op.get_bind(), tables=list(created))

    for table in created:
        op.execute(f"ALTER TABLE circles.{table.name} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE circles.{table.name} FORCE ROW LEVEL SECURITY")
        op.execute(f"REVOKE ALL ON circles.{table.name} FROM PUBLIC, api, worker, restricted_admin")
        op.execute(
            f"CREATE POLICY {table.name}_owner ON circles.{table.name} "
            "FOR ALL TO rise_owner USING (true) WITH CHECK (true)"
        )

    # DB-enforced capacity guard for every live membership insertion.
    op.execute("""CREATE FUNCTION circles.enforce_capacity_on_insert()
    RETURNS trigger
    LANGUAGE plpgsql
    SECURITY DEFINER
    SET search_path = pg_catalog, circles
    AS $$
    DECLARE
      cap smallint;
      live_count bigint;
    BEGIN
      IF NEW.ended_at IS NOT NULL THEN
        RETURN NEW;
      END IF;
      SELECT c.capacity INTO cap
        FROM circles.circles c
       WHERE c.id = NEW.circle_id
         FOR UPDATE;
      IF NOT FOUND THEN
        RAISE EXCEPTION 'circle_not_found';
      END IF;
      SELECT count(*) INTO live_count
        FROM circles.membership_periods mp
       WHERE mp.circle_id = NEW.circle_id
         AND mp.ended_at IS NULL;
      IF live_count >= cap THEN
        RAISE EXCEPTION 'capacity_exceeded';
      END IF;
      RETURN NEW;
    END;
    $$""")

    op.execute("""CREATE TRIGGER trg_membership_capacity_guard
    BEFORE INSERT ON circles.membership_periods
    FOR EACH ROW EXECUTE FUNCTION circles.enforce_capacity_on_insert()""")

    op.execute("""CREATE FUNCTION circles.list_members(p_cid uuid, p_actor uuid)
    RETURNS TABLE(
      principal_id uuid,
      display_name text,
      role text,
      joined_at timestamptz
    )
    LANGUAGE sql
    SECURITY DEFINER
    SET search_path = pg_catalog, circles, identity, safety
    AS $$
      SELECT mp.principal_id, u.display_name, mp.role, mp.joined_at
        FROM circles.membership_periods mp
        JOIN identity.users u ON u.principal_id = mp.principal_id
       WHERE mp.circle_id = p_cid
         AND mp.ended_at IS NULL
         AND NOT safety.is_blocked(p_actor, mp.principal_id)
       ORDER BY (mp.role = 'leader') DESC, mp.joined_at ASC, mp.principal_id ASC;
    $$""")

    op.execute("""CREATE FUNCTION circles.list_circle_requests(p_cid uuid)
    RETURNS TABLE(
      id uuid,
      requester_id uuid,
      display_name text,
      status text,
      invite_generation bigint,
      expires_at timestamptz,
      created_at timestamptz
    )
    LANGUAGE sql
    SECURITY DEFINER
    SET search_path = pg_catalog, circles, identity
    AS $$
      SELECT jr.id, jr.requester_id, u.display_name, jr.status,
             jr.invite_generation, jr.expires_at, jr.created_at
        FROM circles.join_requests jr
        JOIN identity.users u ON u.principal_id = jr.requester_id
       WHERE jr.circle_id = p_cid
         AND jr.status = 'pending'
         AND jr.expires_at > clock_timestamp()
       ORDER BY jr.created_at ASC, jr.id ASC;
    $$""")

    op.execute("""CREATE FUNCTION circles.decide_join_request(
      p_rid uuid,
      p_actor uuid,
      p_decision text,
      p_mid uuid
    )
    RETURNS TABLE(
      outcome text,
      circle_id uuid,
      new_status text,
      version bigint
    )
    LANGUAGE plpgsql
    SECURITY DEFINER
    SET search_path = pg_catalog, circles, safety
    AS $$
    DECLARE
      now_at timestamptz := clock_timestamp();
      req_cid uuid;
      req_user uuid;
      req_status text;
      req_gen bigint;
      req_exp timestamptz;
      c_leader uuid;
      c_state text;
      c_gen bigint;
      c_cap smallint;
      c_ver bigint;
      live_count bigint;
    BEGIN
      SELECT jr.circle_id, jr.requester_id, jr.status, jr.invite_generation, jr.expires_at
        INTO req_cid, req_user, req_status, req_gen, req_exp
        FROM circles.join_requests jr
       WHERE jr.id = p_rid;
      IF NOT FOUND THEN
        RETURN QUERY SELECT 'not_found'::text, NULL::uuid, NULL::text, 0::bigint;
        RETURN;
      END IF;

      SELECT c.leader_id, c.state, c.invite_generation, c.capacity, c.version
        INTO c_leader, c_state, c_gen, c_cap, c_ver
        FROM circles.circles c
       WHERE c.id = req_cid
         FOR UPDATE;

      IF c_leader <> p_actor THEN
        RETURN QUERY SELECT 'forbidden'::text, req_cid, NULL::text, c_ver;
        RETURN;
      END IF;
      IF c_state <> 'active' OR req_status <> 'pending'
         OR req_exp <= now_at OR req_gen <> c_gen THEN
        RETURN QUERY SELECT 'not_pending'::text, req_cid, req_status, c_ver;
        RETURN;
      END IF;
      IF safety.is_blocked(p_actor, req_user) THEN
        RETURN QUERY SELECT 'blocked'::text, req_cid, req_status, c_ver;
        RETURN;
      END IF;

      IF p_decision = 'reject' THEN
        UPDATE circles.join_requests
           SET status = 'rejected', decided_at = now_at
         WHERE id = p_rid;
        RETURN QUERY SELECT 'ok'::text, req_cid, 'rejected'::text, c_ver;
        RETURN;
      END IF;

      SELECT count(*) INTO live_count
        FROM circles.membership_periods mp
       WHERE mp.circle_id = req_cid
         AND mp.ended_at IS NULL;
      IF live_count >= c_cap THEN
        RETURN QUERY SELECT 'capacity_full'::text, req_cid, req_status, c_ver;
        RETURN;
      END IF;

      UPDATE circles.join_requests
         SET status = 'accepted', decided_at = now_at
       WHERE id = p_rid;

      INSERT INTO circles.membership_periods(
        id, circle_id, principal_id, role, joined_at, ended_at, end_reason
      ) VALUES (
        p_mid, req_cid, req_user, 'member', now_at, NULL, NULL
      )
      ON CONFLICT DO NOTHING;

      UPDATE circles.circles c
         SET version = c.version + 1, updated_at = now_at
       WHERE c.id = req_cid
      RETURNING c.version INTO c_ver;

      RETURN QUERY SELECT 'ok'::text, req_cid, 'accepted'::text, c_ver;
    END;
    $$""")

    op.execute("""CREATE FUNCTION circles.get_decided_request(p_rid uuid)
    RETURNS TABLE(circle_id uuid, status text)
    LANGUAGE sql
    SECURITY DEFINER
    SET search_path = pg_catalog, circles
    AS $$
      SELECT jr.circle_id, jr.status
        FROM circles.join_requests jr
       WHERE jr.id = p_rid;
    $$""")

    op.execute("""CREATE FUNCTION circles.exit_member(
      p_cid uuid,
      p_actor uuid,
      p_target uuid,
      p_reason text
    )
    RETURNS TABLE(outcome text, version bigint)
    LANGUAGE plpgsql
    SECURITY DEFINER
    SET search_path = pg_catalog, circles
    AS $$
    DECLARE
      now_at timestamptz := clock_timestamp();
      c_leader uuid;
      c_state text;
      c_ver bigint;
    BEGIN
      SELECT c.leader_id, c.state, c.version
        INTO c_leader, c_state, c_ver
        FROM circles.circles c
       WHERE c.id = p_cid
         FOR UPDATE;
      IF NOT FOUND OR c_state <> 'active' THEN
        RETURN QUERY SELECT 'not_member'::text, 0::bigint;
        RETURN;
      END IF;
      IF p_reason = 'removed' AND p_actor <> c_leader THEN
        RETURN QUERY SELECT 'forbidden'::text, c_ver;
        RETURN;
      END IF;
      IF p_target = c_leader AND p_reason IN ('leave', 'removed') THEN
        RETURN QUERY SELECT 'owner_must_transfer_or_disband'::text, c_ver;
        RETURN;
      END IF;

      UPDATE circles.membership_periods mp
         SET ended_at = now_at,
             end_reason = p_reason
       WHERE mp.circle_id = p_cid
         AND mp.principal_id = p_target
         AND mp.ended_at IS NULL;
      IF NOT FOUND THEN
        RETURN QUERY SELECT 'not_member'::text, c_ver;
        RETURN;
      END IF;

      UPDATE circles.ownership_offers oo
         SET status = 'cancelled',
             decided_at = now_at
       WHERE oo.circle_id = p_cid
         AND oo.status = 'pending'
         AND (oo.successor_id = p_target OR oo.from_leader_id = p_target);

      UPDATE circles.circles c
         SET version = c.version + 1, updated_at = now_at
       WHERE c.id = p_cid
      RETURNING c.version INTO c_ver;

      RETURN QUERY SELECT 'ok'::text, c_ver;
    END;
    $$""")

    op.execute("""CREATE FUNCTION circles.offer_transfer(
      p_cid uuid,
      p_actor uuid,
      p_succ uuid,
      p_oid uuid
    )
    RETURNS TABLE(
      outcome text,
      offer_id uuid,
      expires_at timestamptz,
      created_at timestamptz
    )
    LANGUAGE plpgsql
    SECURITY DEFINER
    SET search_path = pg_catalog, circles, safety
    AS $$
    DECLARE
      now_at timestamptz := clock_timestamp();
      exp_at timestamptz := now_at + interval '7 days';
      c_leader uuid;
      c_state text;
    BEGIN
      SELECT c.leader_id, c.state
        INTO c_leader, c_state
        FROM circles.circles c
       WHERE c.id = p_cid
         FOR UPDATE;
      IF NOT FOUND OR c_state <> 'active' THEN
        RETURN QUERY SELECT 'not_found'::text, NULL::uuid, NULL::timestamptz, NULL::timestamptz;
        RETURN;
      END IF;
      IF c_leader <> p_actor THEN
        RETURN QUERY SELECT 'forbidden'::text, NULL::uuid, NULL::timestamptz, NULL::timestamptz;
        RETURN;
      END IF;
      IF p_succ = p_actor OR NOT EXISTS (
        SELECT 1 FROM circles.membership_periods mp
         WHERE mp.circle_id = p_cid
           AND mp.principal_id = p_succ
           AND mp.ended_at IS NULL
      ) THEN
        RETURN QUERY SELECT
          'invalid_successor'::text, NULL::uuid, NULL::timestamptz, NULL::timestamptz;
        RETURN;
      END IF;
      IF safety.is_blocked(p_actor, p_succ) THEN
        RETURN QUERY SELECT 'blocked'::text, NULL::uuid, NULL::timestamptz, NULL::timestamptz;
        RETURN;
      END IF;

      UPDATE circles.ownership_offers oo
         SET status = 'cancelled', decided_at = now_at
       WHERE oo.circle_id = p_cid
         AND oo.status = 'pending';

      INSERT INTO circles.ownership_offers(
        id, circle_id, from_leader_id, successor_id, status, expires_at, created_at, decided_at
      ) VALUES (
        p_oid, p_cid, p_actor, p_succ, 'pending', exp_at, now_at, NULL
      );
      RETURN QUERY SELECT 'ok'::text, p_oid, exp_at, now_at;
    END;
    $$""")

    op.execute("""CREATE FUNCTION circles.get_transfer_offer(p_oid uuid, p_actor uuid)
    RETURNS TABLE(
      id uuid,
      circle_id uuid,
      from_leader_id uuid,
      successor_id uuid,
      status text,
      expires_at timestamptz,
      created_at timestamptz
    )
    LANGUAGE sql
    SECURITY DEFINER
    SET search_path = pg_catalog, circles
    AS $$
      SELECT oo.id, oo.circle_id, oo.from_leader_id, oo.successor_id,
             oo.status, oo.expires_at, oo.created_at
        FROM circles.ownership_offers oo
       WHERE oo.id = p_oid
         AND (oo.from_leader_id = p_actor OR oo.successor_id = p_actor);
    $$""")

    op.execute("""CREATE FUNCTION circles.list_own_transfers(p_actor uuid)
    RETURNS TABLE(
      id uuid,
      circle_id uuid,
      from_leader_id uuid,
      successor_id uuid,
      status text,
      expires_at timestamptz,
      created_at timestamptz
    )
    LANGUAGE sql
    SECURITY DEFINER
    SET search_path = pg_catalog, circles
    AS $$
      SELECT oo.id, oo.circle_id, oo.from_leader_id, oo.successor_id,
             oo.status, oo.expires_at, oo.created_at
        FROM circles.ownership_offers oo
       WHERE oo.successor_id = p_actor
         AND oo.status = 'pending'
         AND oo.expires_at > clock_timestamp()
       ORDER BY oo.created_at DESC, oo.id ASC;
    $$""")

    op.execute("""CREATE FUNCTION circles.accept_transfer(p_oid uuid, p_actor uuid)
    RETURNS TABLE(outcome text, circle_id uuid, version bigint)
    LANGUAGE plpgsql
    SECURITY DEFINER
    SET search_path = pg_catalog, circles
    AS $$
    DECLARE
      now_at timestamptz := clock_timestamp();
      o_cid uuid;
      o_from uuid;
      o_succ uuid;
      o_status text;
      o_exp timestamptz;
      c_state text;
      c_ver bigint;
    BEGIN
      SELECT oo.circle_id, oo.from_leader_id, oo.successor_id, oo.status, oo.expires_at
        INTO o_cid, o_from, o_succ, o_status, o_exp
        FROM circles.ownership_offers oo
       WHERE oo.id = p_oid
         FOR UPDATE;
      IF NOT FOUND THEN
        RETURN QUERY SELECT 'not_found'::text, NULL::uuid, 0::bigint;
        RETURN;
      END IF;
      IF o_succ <> p_actor THEN
        RETURN QUERY SELECT 'forbidden'::text, o_cid, 0::bigint;
        RETURN;
      END IF;
      IF o_status <> 'pending' THEN
        RETURN QUERY SELECT 'not_pending'::text, o_cid, 0::bigint;
        RETURN;
      END IF;
      IF o_exp <= now_at THEN
        UPDATE circles.ownership_offers SET status = 'expired', decided_at = now_at
         WHERE id = p_oid;
        RETURN QUERY SELECT 'expired'::text, o_cid, 0::bigint;
        RETURN;
      END IF;

      SELECT c.state, c.version INTO c_state, c_ver
        FROM circles.circles c
       WHERE c.id = o_cid
         FOR UPDATE;
      IF c_state <> 'active' OR NOT EXISTS (
        SELECT 1 FROM circles.membership_periods mp
         WHERE mp.circle_id = o_cid
           AND mp.principal_id = p_actor
           AND mp.ended_at IS NULL
      ) THEN
        RETURN QUERY SELECT 'not_member'::text, o_cid, c_ver;
        RETURN;
      END IF;

      UPDATE circles.membership_periods mp
         SET role = 'member'
       WHERE mp.circle_id = o_cid
         AND mp.principal_id = o_from
         AND mp.ended_at IS NULL;

      UPDATE circles.membership_periods mp
         SET role = 'leader'
       WHERE mp.circle_id = o_cid
         AND mp.principal_id = p_actor
         AND mp.ended_at IS NULL;

      UPDATE circles.circles c
         SET leader_id = p_actor,
             version = c.version + 1,
             updated_at = now_at
       WHERE c.id = o_cid
      RETURNING c.version INTO c_ver;

      UPDATE circles.ownership_offers
         SET status = 'accepted',
             decided_at = now_at
       WHERE id = p_oid;

      RETURN QUERY SELECT 'ok'::text, o_cid, c_ver;
    END;
    $$""")

    op.execute("""CREATE FUNCTION circles.disband_circle(p_cid uuid, p_actor uuid)
    RETURNS TABLE(outcome text, version bigint)
    LANGUAGE plpgsql
    SECURITY DEFINER
    SET search_path = pg_catalog, circles
    AS $$
    DECLARE
      now_at timestamptz := clock_timestamp();
      c_leader uuid;
      c_state text;
      c_ver bigint;
    BEGIN
      SELECT c.leader_id, c.state, c.version
        INTO c_leader, c_state, c_ver
        FROM circles.circles c
       WHERE c.id = p_cid
         FOR UPDATE;
      IF NOT FOUND THEN
        RETURN QUERY SELECT 'not_found'::text, 0::bigint;
        RETURN;
      END IF;
      IF c_leader <> p_actor THEN
        RETURN QUERY SELECT 'forbidden'::text, c_ver;
        RETURN;
      END IF;
      IF c_state = 'disbanded' THEN
        RETURN QUERY SELECT 'already_disbanded'::text, c_ver;
        RETURN;
      END IF;

      UPDATE circles.circles c
         SET state = 'disbanded',
             version = c.version + 1,
             updated_at = now_at
       WHERE c.id = p_cid
      RETURNING c.version INTO c_ver;

      UPDATE circles.membership_periods
         SET ended_at = now_at,
             end_reason = 'disband'
       WHERE circle_id = p_cid
         AND ended_at IS NULL;

      UPDATE circles.join_requests
         SET status = 'cancelled_rotation',
             decided_at = now_at
       WHERE circle_id = p_cid
         AND status = 'pending';

      UPDATE circles.ownership_offers
         SET status = 'cancelled',
             decided_at = now_at
       WHERE circle_id = p_cid
         AND status = 'pending';

      RETURN QUERY SELECT 'ok'::text, c_ver;
    END;
    $$""")

    for fn in (
        "list_members(uuid,uuid)",
        "list_circle_requests(uuid)",
        "decide_join_request(uuid,uuid,text,uuid)",
        "get_decided_request(uuid)",
        "exit_member(uuid,uuid,uuid,text)",
        "offer_transfer(uuid,uuid,uuid,uuid)",
        "get_transfer_offer(uuid,uuid)",
        "list_own_transfers(uuid)",
        "accept_transfer(uuid,uuid)",
        "disband_circle(uuid,uuid)",
    ):
        op.execute(f"REVOKE ALL ON FUNCTION circles.{fn} FROM PUBLIC")
        op.execute(f"GRANT EXECUTE ON FUNCTION circles.{fn} TO api")


def downgrade() -> None:
    if os.getenv("APP_ENV") != "test":
        raise RuntimeError("disposable test database only")
    for fn in (
        "disband_circle(uuid,uuid)",
        "accept_transfer(uuid,uuid)",
        "list_own_transfers(uuid)",
        "get_transfer_offer(uuid,uuid)",
        "offer_transfer(uuid,uuid,uuid,uuid)",
        "exit_member(uuid,uuid,uuid,text)",
        "get_decided_request(uuid)",
        "decide_join_request(uuid,uuid,text,uuid)",
        "list_circle_requests(uuid)",
        "list_members(uuid,uuid)",
    ):
        op.execute(f"DROP FUNCTION circles.{fn}")
    op.execute("DROP TRIGGER trg_membership_capacity_guard ON circles.membership_periods")
    op.execute("DROP FUNCTION circles.enforce_capacity_on_insert()")
    op.drop_table("ownership_offers", schema="circles")
