"""Consent schema: versioned contracts, scopes, hidden_apps, FORCE RLS, and routines."""

import os

import sqlalchemy as sa
from alembic import op

from app.domains.circles.schema_v1 import tables as circle_tables
from app.domains.consent.schema_v1 import tables as consent_tables
from app.domains.identity.schema_v1 import tables as identity_tables

revision = "s32_001"
down_revision = "s30_001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("CREATE SCHEMA consent")
    op.execute("REVOKE ALL ON SCHEMA consent FROM PUBLIC")
    op.execute("GRANT USAGE ON SCHEMA consent TO api, worker")

    meta = sa.MetaData()
    identity_tables(meta)
    circle_tables(meta)
    created = consent_tables(meta)
    for table in created:
        table.create(op.get_bind())

    for table in created:
        op.execute(f"ALTER TABLE consent.{table.name} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE consent.{table.name} FORCE ROW LEVEL SECURITY")
        op.execute(
            f"REVOKE ALL ON consent.{table.name} FROM PUBLIC, api, worker, restricted_admin"
        )
        op.execute(
            f"CREATE POLICY {table.name}_owner ON consent.{table.name} "
            "FOR ALL TO rise_owner USING (true) WITH CHECK (true)"
        )

    op.execute("""CREATE FUNCTION consent.offer_contract(
      p_id uuid,
      p_circle uuid,
      p_doer uuid,
      p_helper uuid,
      p_scopes text[],
      p_conditions jsonb,
      p_expires timestamptz
    )
    RETURNS TABLE(
      outcome text,
      id uuid,
      version bigint,
      state text,
      created_at timestamptz,
      updated_at timestamptz
    )
    LANGUAGE plpgsql
    SECURITY DEFINER
    SET search_path = pg_catalog, consent, circles, safety
    AS $$
    DECLARE
      v_now timestamptz := clock_timestamp();
      v_s text;
    BEGIN
      IF p_doer = p_helper THEN
        RETURN QUERY SELECT 'self_grant'::text, NULL::uuid, 0::bigint, NULL::text, v_now, v_now;
        RETURN;
      END IF;

      IF NOT EXISTS (
        SELECT 1 FROM circles.membership_periods mp
         WHERE mp.circle_id = p_circle AND mp.principal_id = p_doer AND mp.ended_at IS NULL
      ) OR NOT EXISTS (
        SELECT 1 FROM circles.membership_periods mp
         WHERE mp.circle_id = p_circle AND mp.principal_id = p_helper AND mp.ended_at IS NULL
      ) THEN
        RETURN QUERY SELECT 'forbidden'::text, NULL::uuid, 0::bigint, NULL::text, v_now, v_now;
        RETURN;
      END IF;

      IF safety.is_blocked(p_doer, p_helper) THEN
        RETURN QUERY SELECT 'forbidden'::text, NULL::uuid, 0::bigint, NULL::text, v_now, v_now;
        RETURN;
      END IF;

      IF EXISTS (
        SELECT 1 FROM consent.contracts c
         WHERE c.circle_id = p_circle
           AND c.doer_id = p_doer
           AND c.helper_id = p_helper
           AND c.state IN ('pending', 'active')
      ) THEN
        RETURN QUERY SELECT 'conflict'::text, NULL::uuid, 0::bigint, NULL::text, v_now, v_now;
        RETURN;
      END IF;

      INSERT INTO consent.contracts(
        id, circle_id, doer_id, helper_id, current_version, state, expires_at, created_at, updated_at
      ) VALUES (
        p_id, p_circle, p_doer, p_helper, 1, 'pending', p_expires, v_now, v_now
      );

      INSERT INTO consent.contract_versions(
        id, contract_id, version, conditions, expires_at, state, decided_at, created_at
      ) VALUES (
        gen_random_uuid(), p_id, 1, p_conditions, p_expires, 'pending', NULL, v_now
      );

      FOREACH v_s IN ARRAY ARRAY[
        'total', 'named_app', 'last_used', 'unlock_indicator', 'active_indicator',
        'reminder', 'nudge', 'partner_alert', 'timeout'
      ] LOOP
        INSERT INTO consent.contract_scopes(contract_id, version, scope, enabled)
        VALUES (p_id, 1, v_s, v_s = ANY(p_scopes));
      END LOOP;

      INSERT INTO consent.consent_events(id, contract_id, actor_id, event_kind, version, created_at)
      VALUES (gen_random_uuid(), p_id, p_doer, 'offered', 1, v_now);

      RETURN QUERY SELECT 'created'::text, p_id, 1::bigint, 'pending'::text, v_now, v_now;
    END;
    $$""")

    op.execute("""CREATE FUNCTION consent.decide_contract(
      p_id uuid,
      p_helper uuid,
      p_version bigint,
      p_accept boolean
    )
    RETURNS TABLE(outcome text, circle_id uuid, doer_id uuid, state text, version bigint)
    LANGUAGE plpgsql
    SECURITY DEFINER
    SET search_path = pg_catalog, consent, circles, safety
    AS $$
    DECLARE
      v_c consent.contracts%ROWTYPE;
      v_new_state text := CASE WHEN p_accept THEN 'active' ELSE 'declined' END;
      v_ev_kind text := CASE WHEN p_accept THEN 'accepted' ELSE 'declined' END;
      v_now timestamptz := clock_timestamp();
    BEGIN
      SELECT * INTO v_c FROM consent.contracts c WHERE c.id = p_id FOR UPDATE;
      IF NOT FOUND OR (v_c.helper_id <> p_helper AND v_c.doer_id <> p_helper) THEN
        RETURN QUERY SELECT 'not_found'::text, NULL::uuid, NULL::uuid, NULL::text, 0::bigint;
        RETURN;
      END IF;
      IF v_c.helper_id <> p_helper THEN
        RETURN QUERY SELECT 'forbidden'::text, v_c.circle_id, v_c.doer_id, v_c.state, v_c.current_version;
        RETURN;
      END IF;
      IF v_c.state <> 'pending' OR v_c.current_version <> p_version THEN
        RETURN QUERY SELECT 'conflict'::text, v_c.circle_id, v_c.doer_id, v_c.state, v_c.current_version;
        RETURN;
      END IF;
      IF v_c.expires_at <= v_now THEN
        UPDATE consent.contracts c SET state = 'expired', updated_at = v_now WHERE c.id = p_id;
        UPDATE consent.contract_versions cv SET state = 'expired'
         WHERE cv.contract_id = p_id AND cv.version = p_version;
        RETURN QUERY SELECT 'conflict'::text, v_c.circle_id, v_c.doer_id, 'expired'::text, v_c.current_version;
        RETURN;
      END IF;
      IF p_accept AND (
        NOT EXISTS (
          SELECT 1 FROM circles.membership_periods mp
           WHERE mp.circle_id = v_c.circle_id AND mp.principal_id = v_c.doer_id AND mp.ended_at IS NULL
        ) OR NOT EXISTS (
          SELECT 1 FROM circles.membership_periods mp
           WHERE mp.circle_id = v_c.circle_id AND mp.principal_id = v_c.helper_id AND mp.ended_at IS NULL
        ) OR safety.is_blocked(v_c.doer_id, v_c.helper_id)
      ) THEN
        RETURN QUERY SELECT 'forbidden'::text, v_c.circle_id, v_c.doer_id, v_c.state, v_c.current_version;
        RETURN;
      END IF;

      UPDATE consent.contracts c SET state = v_new_state, updated_at = v_now WHERE c.id = p_id;
      UPDATE consent.contract_versions cv
         SET state = v_new_state, decided_at = v_now
       WHERE cv.contract_id = p_id AND cv.version = p_version;
      INSERT INTO consent.consent_events(id, contract_id, actor_id, event_kind, version, created_at)
      VALUES (gen_random_uuid(), p_id, p_helper, v_ev_kind, p_version, v_now);

      RETURN QUERY SELECT 'ok'::text, v_c.circle_id, v_c.doer_id, v_new_state, p_version;
    END;
    $$""")

    op.execute("""CREATE FUNCTION consent.revoke_contract(p_id uuid, p_actor uuid)
    RETURNS TABLE(outcome text, circle_id uuid, doer_id uuid, helper_id uuid, version bigint)
    LANGUAGE plpgsql
    SECURITY DEFINER
    SET search_path = pg_catalog, consent
    AS $$
    DECLARE
      v_c consent.contracts%ROWTYPE;
      v_now timestamptz := clock_timestamp();
    BEGIN
      SELECT * INTO v_c FROM consent.contracts c WHERE c.id = p_id FOR UPDATE;
      IF NOT FOUND OR (v_c.doer_id <> p_actor AND v_c.helper_id <> p_actor) THEN
        RETURN QUERY SELECT 'not_found'::text, NULL::uuid, NULL::uuid, NULL::uuid, 0::bigint;
        RETURN;
      END IF;
      IF v_c.state IN ('pending', 'active') THEN
        UPDATE consent.contracts SET state = 'revoked', updated_at = v_now WHERE id = p_id;
        UPDATE consent.contract_versions AS cv
           SET state = 'revoked', decided_at = COALESCE(cv.decided_at, v_now)
         WHERE cv.contract_id = p_id AND cv.version = v_c.current_version;
        INSERT INTO consent.consent_events(id, contract_id, actor_id, event_kind, version, created_at)
        VALUES (gen_random_uuid(), p_id, p_actor, 'revoked', v_c.current_version, v_now);
      END IF;
      RETURN QUERY SELECT 'ok'::text, v_c.circle_id, v_c.doer_id, v_c.helper_id, v_c.current_version;
    END;
    $$""")

    op.execute("""CREATE FUNCTION consent.replace_contract(
      p_id uuid,
      p_doer uuid,
      p_version bigint,
      p_scopes text[],
      p_conditions jsonb,
      p_expires timestamptz
    )
    RETURNS TABLE(outcome text, new_version bigint, updated_at timestamptz)
    LANGUAGE plpgsql
    SECURITY DEFINER
    SET search_path = pg_catalog, consent
    AS $$
    DECLARE
      v_c consent.contracts%ROWTYPE;
      v_new_ver bigint;
      v_now timestamptz := clock_timestamp();
      v_s text;
    BEGIN
      SELECT * INTO v_c FROM consent.contracts c WHERE c.id = p_id FOR UPDATE;
      IF NOT FOUND OR (v_c.doer_id <> p_doer AND v_c.helper_id <> p_doer) THEN
        RETURN QUERY SELECT 'not_found'::text, 0::bigint, v_now;
        RETURN;
      END IF;
      IF v_c.doer_id <> p_doer THEN
        RETURN QUERY SELECT 'forbidden'::text, v_c.current_version, v_now;
        RETURN;
      END IF;
      IF v_c.current_version <> p_version OR v_c.state NOT IN ('pending', 'active') THEN
        RETURN QUERY SELECT 'conflict'::text, v_c.current_version, v_now;
        RETURN;
      END IF;

      v_new_ver := v_c.current_version + 1;
      UPDATE consent.contract_versions cv
         SET state = 'superseded'
       WHERE cv.contract_id = p_id AND cv.version = v_c.current_version;

      UPDATE consent.contracts c
         SET current_version = v_new_ver,
             state = 'pending',
             expires_at = p_expires,
             updated_at = v_now
       WHERE c.id = p_id;

      INSERT INTO consent.contract_versions(
        id, contract_id, version, conditions, expires_at, state, decided_at, created_at
      ) VALUES (
        gen_random_uuid(), p_id, v_new_ver, p_conditions, p_expires, 'pending', NULL, v_now
      );

      FOREACH v_s IN ARRAY ARRAY[
        'total', 'named_app', 'last_used', 'unlock_indicator', 'active_indicator',
        'reminder', 'nudge', 'partner_alert', 'timeout'
      ] LOOP
        INSERT INTO consent.contract_scopes(contract_id, version, scope, enabled)
        VALUES (p_id, v_new_ver, v_s, v_s = ANY(p_scopes));
      END LOOP;

      INSERT INTO consent.consent_events(id, contract_id, actor_id, event_kind, version, created_at)
      VALUES (gen_random_uuid(), p_id, p_doer, 'replaced', v_new_ver, v_now);

      RETURN QUERY SELECT 'ok'::text, v_new_ver, v_now;
    END;
    $$""")

    op.execute("""CREATE FUNCTION consent.evaluate_grant(
      p_circle uuid,
      p_doer uuid,
      p_helper uuid,
      p_scope text,
      p_pkg text
    )
    RETURNS boolean
    LANGUAGE sql
    SECURITY DEFINER
    SET search_path = pg_catalog, consent, circles, safety
    AS $$
      SELECT EXISTS (
        SELECT 1
          FROM consent.contracts c
          JOIN consent.contract_versions cv
            ON cv.contract_id = c.id AND cv.version = c.current_version
          JOIN consent.contract_scopes cs
            ON cs.contract_id = c.id AND cs.version = c.current_version
          JOIN circles.membership_periods md
            ON md.circle_id = c.circle_id AND md.principal_id = c.doer_id AND md.ended_at IS NULL
          JOIN circles.membership_periods mh
            ON mh.circle_id = c.circle_id AND mh.principal_id = c.helper_id AND mh.ended_at IS NULL
         WHERE c.circle_id = p_circle
           AND c.doer_id = p_doer
           AND c.helper_id = p_helper
           AND c.state = 'active'
           AND cv.state = 'active'
           AND c.expires_at > clock_timestamp()
           AND cv.expires_at > clock_timestamp()
           AND cs.scope = p_scope
           AND cs.enabled = true
           AND NOT safety.is_blocked(p_doer, p_helper)
           AND (
             p_pkg IS NULL
             OR NOT EXISTS (
               SELECT 1 FROM consent.hidden_apps ha
                WHERE ha.owner_id = p_doer AND ha.package_name = p_pkg
             )
           )
      );
    $$""")

    op.execute("""CREATE FUNCTION consent.set_hidden_apps(p_owner uuid, p_pkgs text[])
    RETURNS void
    LANGUAGE plpgsql
    SECURITY DEFINER
    SET search_path = pg_catalog, consent
    AS $$
    BEGIN
      DELETE FROM consent.hidden_apps WHERE owner_id = p_owner;
      INSERT INTO consent.hidden_apps(owner_id, package_name, updated_at)
      SELECT p_owner, DISTINCT_PKG, clock_timestamp()
        FROM unnest(p_pkgs) AS DISTINCT_PKG
      ON CONFLICT DO NOTHING;
    END;
    $$""")

    op.execute("""CREATE FUNCTION consent.list_for_actor(p_actor uuid)
    RETURNS TABLE(
      id uuid,
      circle_id uuid,
      doer_id uuid,
      helper_id uuid,
      version bigint,
      state text,
      conditions jsonb,
      expires_at timestamptz,
      created_at timestamptz,
      updated_at timestamptz,
      enabled_scopes text[]
    )
    LANGUAGE sql
    SECURITY DEFINER
    SET search_path = pg_catalog, consent
    AS $$
      SELECT c.id, c.circle_id, c.doer_id, c.helper_id, c.current_version, c.state,
             cv.conditions, c.expires_at, c.created_at, c.updated_at,
             ARRAY(
               SELECT cs.scope FROM consent.contract_scopes cs
                WHERE cs.contract_id = c.id
                  AND cs.version = c.current_version
                  AND cs.enabled = true
             )
        FROM consent.contracts c
        JOIN consent.contract_versions cv
          ON cv.contract_id = c.id AND cv.version = c.current_version
       WHERE c.doer_id = p_actor OR c.helper_id = p_actor
       ORDER BY c.updated_at DESC, c.id ASC;
    $$""")

    op.execute("""CREATE FUNCTION consent.revoke_for_member(p_circle uuid, p_user uuid)
    RETURNS integer
    LANGUAGE plpgsql
    SECURITY DEFINER
    SET search_path = pg_catalog, consent
    AS $$
    DECLARE
      v_count integer;
    BEGIN
      UPDATE consent.contracts c
         SET state = 'revoked', updated_at = clock_timestamp()
       WHERE c.circle_id = p_circle
         AND (c.doer_id = p_user OR c.helper_id = p_user)
         AND c.state IN ('pending', 'active');
      GET DIAGNOSTICS v_count = ROW_COUNT;
      RETURN v_count;
    END;
    $$""")

    op.execute("""CREATE FUNCTION consent.revoke_for_circle(p_circle uuid)
    RETURNS integer
    LANGUAGE plpgsql
    SECURITY DEFINER
    SET search_path = pg_catalog, consent
    AS $$
    DECLARE
      v_count integer;
    BEGIN
      UPDATE consent.contracts c
         SET state = 'revoked', updated_at = clock_timestamp()
       WHERE c.circle_id = p_circle
         AND c.state IN ('pending', 'active');
      GET DIAGNOSTICS v_count = ROW_COUNT;
      RETURN v_count;
    END;
    $$""")

    op.execute("""CREATE FUNCTION consent.revoke_for_pair(p_a uuid, p_b uuid)
    RETURNS integer
    LANGUAGE plpgsql
    SECURITY DEFINER
    SET search_path = pg_catalog, consent
    AS $$
    DECLARE
      v_count integer;
    BEGIN
      UPDATE consent.contracts c
         SET state = 'revoked', updated_at = clock_timestamp()
       WHERE ((c.doer_id = p_a AND c.helper_id = p_b) OR (c.doer_id = p_b AND c.helper_id = p_a))
         AND c.state IN ('pending', 'active');
      GET DIAGNOSTICS v_count = ROW_COUNT;
      RETURN v_count;
    END;
    $$""")

    for fn in (
        "offer_contract(uuid,uuid,uuid,uuid,text[],jsonb,timestamptz)",
        "decide_contract(uuid,uuid,bigint,boolean)",
        "revoke_contract(uuid,uuid)",
        "replace_contract(uuid,uuid,bigint,text[],jsonb,timestamptz)",
        "set_hidden_apps(uuid,text[])",
        "list_for_actor(uuid)",
    ):
        op.execute(f"REVOKE ALL ON FUNCTION consent.{fn} FROM PUBLIC")
        op.execute(f"GRANT EXECUTE ON FUNCTION consent.{fn} TO api")

    op.execute(
        "REVOKE ALL ON FUNCTION consent.evaluate_grant(uuid,uuid,uuid,text,text) FROM PUBLIC"
    )
    op.execute(
        "GRANT EXECUTE ON FUNCTION consent.evaluate_grant(uuid,uuid,uuid,text,text) TO api, worker"
    )
    for fn in (
        "revoke_for_member(uuid,uuid)",
        "revoke_for_circle(uuid)",
        "revoke_for_pair(uuid,uuid)",
    ):
        op.execute(f"REVOKE ALL ON FUNCTION consent.{fn} FROM PUBLIC")
        op.execute(f"GRANT EXECUTE ON FUNCTION consent.{fn} TO worker")


def downgrade() -> None:
    if os.getenv("APP_ENV") != "test":
        raise RuntimeError("disposable test database only")
    for fn in (
        "revoke_for_pair(uuid,uuid)",
        "revoke_for_circle(uuid)",
        "revoke_for_member(uuid,uuid)",
        "list_for_actor(uuid)",
        "set_hidden_apps(uuid,text[])",
        "evaluate_grant(uuid,uuid,uuid,text,text)",
        "replace_contract(uuid,uuid,bigint,text[],jsonb,timestamptz)",
        "revoke_contract(uuid,uuid)",
        "decide_contract(uuid,uuid,bigint,boolean)",
        "offer_contract(uuid,uuid,uuid,uuid,text[],jsonb,timestamptz)",
    ):
        op.execute(f"DROP FUNCTION consent.{fn}")
    for name in (
        "consent_events",
        "hidden_apps",
        "contract_scopes",
        "contract_versions",
        "contracts",
    ):
        op.drop_table(name, schema="consent")
    op.execute("DROP SCHEMA consent")
