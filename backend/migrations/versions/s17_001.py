"""Contact safety user_blocks, safety_reports, moderation_actions, and scoped routines."""

import os

import sqlalchemy as sa
from alembic import op

from app.domains.safety.schema_v1 import tables as safety_tables

revision = "s17_001"
down_revision = "s16_001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("CREATE SCHEMA safety")
    op.execute("REVOKE ALL ON SCHEMA safety FROM PUBLIC")
    op.execute("GRANT USAGE ON SCHEMA safety TO api, worker, restricted_admin")

    meta = sa.MetaData()
    created = safety_tables(meta)
    meta.create_all(op.get_bind())

    for table in created:
        op.execute(f"ALTER TABLE safety.{table.name} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE safety.{table.name} FORCE ROW LEVEL SECURITY")
        op.execute(f"REVOKE ALL ON safety.{table.name} FROM PUBLIC, api, worker, restricted_admin")
        op.execute(
            f"CREATE POLICY {table.name}_owner ON safety.{table.name} "
            "FOR ALL TO rise_owner USING (true) WITH CHECK (true)"
        )

    op.execute("""CREATE FUNCTION safety.put_block(
      p_blocker uuid,
      p_blocked uuid,
      p_id uuid
    )
    RETURNS TABLE(id uuid, newly_blocked boolean, updated_at timestamptz)
    LANGUAGE plpgsql
    SECURITY DEFINER
    SET search_path = pg_catalog, safety
    AS $$
    DECLARE
      now_at timestamptz := clock_timestamp();
      existing_id uuid;
      existing_at timestamptz;
    BEGIN
      IF p_blocker = p_blocked THEN
        RAISE EXCEPTION 'self_block_forbidden';
      END IF;
      SELECT ub.id, ub.updated_at
        INTO existing_id, existing_at
        FROM safety.user_blocks ub
       WHERE ub.blocker_id = p_blocker
         AND ub.blocked_id = p_blocked
         AND ub.active = true
         FOR UPDATE;
      IF FOUND THEN
        RETURN QUERY SELECT existing_id, false, existing_at;
        RETURN;
      END IF;
      INSERT INTO safety.user_blocks(
        id, blocker_id, blocked_id, active, created_at, updated_at
      ) VALUES (
        p_id, p_blocker, p_blocked, true, now_at, now_at
      );
      RETURN QUERY SELECT p_id, true, now_at;
    END;
    $$""")

    op.execute("""CREATE FUNCTION safety.delete_block(p_blocker uuid, p_blocked uuid)
    RETURNS boolean
    LANGUAGE plpgsql
    SECURITY DEFINER
    SET search_path = pg_catalog, safety
    AS $$
    BEGIN
      UPDATE safety.user_blocks ub
         SET active = false,
             updated_at = clock_timestamp()
       WHERE ub.blocker_id = p_blocker
         AND ub.blocked_id = p_blocked
         AND ub.active = true;
      RETURN FOUND;
    END;
    $$""")

    op.execute("""CREATE FUNCTION safety.list_blocks(p_blocker uuid, p_limit integer)
    RETURNS TABLE(blocked_id uuid, updated_at timestamptz)
    LANGUAGE sql
    SECURITY DEFINER
    SET search_path = pg_catalog, safety
    AS $$
      SELECT ub.blocked_id, ub.updated_at
        FROM safety.user_blocks ub
       WHERE ub.blocker_id = p_blocker
         AND ub.active = true
       ORDER BY ub.updated_at DESC, ub.blocked_id ASC
       LIMIT LEAST(GREATEST(p_limit, 1), 50);
    $$""")

    op.execute("""CREATE FUNCTION safety.is_blocked(p_a uuid, p_b uuid)
    RETURNS boolean
    LANGUAGE sql
    SECURITY DEFINER
    SET search_path = pg_catalog, safety
    AS $$
      SELECT EXISTS (
        SELECT 1
          FROM safety.user_blocks ub
         WHERE ub.active = true
           AND (
             (ub.blocker_id = p_a AND ub.blocked_id = p_b)
             OR (ub.blocker_id = p_b AND ub.blocked_id = p_a)
           )
      );
    $$""")

    op.execute("""CREATE FUNCTION safety.has_accepted_terms(p_actor uuid)
    RETURNS boolean
    LANGUAGE sql
    SECURITY DEFINER
    SET search_path = pg_catalog, identity
    AS $$
      SELECT EXISTS (
        SELECT 1
          FROM identity.terms_acceptances ta
          JOIN identity.principals p ON p.id = ta.principal_id
         WHERE ta.principal_id = p_actor
           AND p.state = 'active'
      );
    $$""")

    op.execute("""CREATE FUNCTION safety.create_report(
      p_id uuid,
      p_reporter uuid,
      p_kind text,
      p_target uuid,
      p_reason text
    )
    RETURNS TABLE(report_id uuid, status text, escalation_due_at timestamptz)
    LANGUAGE plpgsql
    SECURITY DEFINER
    SET search_path = pg_catalog, safety, admin
    AS $$
    DECLARE
      now_at timestamptz := clock_timestamp();
      due_at timestamptz := now_at + interval '24 hours';
      mod_id uuid;
    BEGIN
      INSERT INTO safety.safety_reports(
        id, reporter_id, kind, target_id, reason, status, escalation_due_at, created_at
      ) VALUES (
        p_id, p_reporter, p_kind, p_target, p_reason, 'open', due_at, now_at
      );
      SELECT ap.id INTO mod_id
        FROM admin.admin_principals ap
        JOIN admin.role_bindings rb ON rb.admin_principal_id = ap.id
       WHERE ap.active = true
         AND rb.active = true
         AND rb.role IN ('moderator', 'safety_lead')
       ORDER BY ap.created_at ASC, ap.id ASC
       LIMIT 1;
      IF FOUND THEN
        INSERT INTO admin.case_assignments(
          id, case_ref, case_kind, assigned_admin_id, status, assigned_at
        ) VALUES (
          gen_random_uuid(), p_id, 'safety', mod_id, 'open', now_at
        )
        ON CONFLICT (case_ref, assigned_admin_id) DO NOTHING;
      END IF;
      RETURN QUERY SELECT p_id, 'open'::text, due_at;
    END;
    $$""")

    op.execute("""CREATE FUNCTION safety.get_own_report(p_id uuid, p_reporter uuid)
    RETURNS TABLE(report_id uuid, status text, escalation_due_at timestamptz)
    LANGUAGE sql
    SECURITY DEFINER
    SET search_path = pg_catalog, safety
    AS $$
      SELECT sr.id, sr.status, sr.escalation_due_at
        FROM safety.safety_reports sr
       WHERE sr.id = p_id
         AND sr.reporter_id = p_reporter;
    $$""")

    op.execute("""CREATE FUNCTION safety.escalate_if_overdue(p_report_id uuid)
    RETURNS boolean
    LANGUAGE plpgsql
    SECURITY DEFINER
    SET search_path = pg_catalog, safety
    AS $$
    BEGIN
      UPDATE safety.safety_reports sr
         SET status = 'escalated'
       WHERE sr.id = p_report_id
         AND sr.status = 'open'
         AND sr.escalation_due_at <= clock_timestamp();
      RETURN FOUND;
    END;
    $$""")

    op.execute("""CREATE FUNCTION safety.list_assigned_safety_cases(p_admin_id uuid)
    RETURNS TABLE(
      report_id uuid,
      kind text,
      target_id uuid,
      reason text,
      status text,
      escalation_due_at timestamptz,
      created_at timestamptz
    )
    LANGUAGE sql
    SECURITY DEFINER
    SET search_path = pg_catalog, safety, admin
    AS $$
      SELECT sr.id, sr.kind, sr.target_id, sr.reason, sr.status,
             sr.escalation_due_at, sr.created_at
        FROM safety.safety_reports sr
        JOIN admin.case_assignments ca ON ca.case_ref = sr.id
       WHERE ca.assigned_admin_id = p_admin_id
         AND ca.case_kind = 'safety'
       ORDER BY sr.created_at DESC, sr.id ASC;
    $$""")

    op.execute("""CREATE FUNCTION safety.get_assigned_safety_case(
      p_admin_id uuid,
      p_report_id uuid
    )
    RETURNS TABLE(
      report_id uuid,
      kind text,
      target_id uuid,
      reason text,
      status text,
      escalation_due_at timestamptz,
      created_at timestamptz
    )
    LANGUAGE sql
    SECURITY DEFINER
    SET search_path = pg_catalog, safety, admin
    AS $$
      SELECT sr.id, sr.kind, sr.target_id, sr.reason, sr.status,
             sr.escalation_due_at, sr.created_at
        FROM safety.safety_reports sr
        JOIN admin.case_assignments ca ON ca.case_ref = sr.id
       WHERE ca.assigned_admin_id = p_admin_id
         AND ca.case_kind = 'safety'
         AND sr.id = p_report_id;
    $$""")

    op.execute("""CREATE FUNCTION safety.apply_moderation_action(
      p_admin_id uuid,
      p_session_id uuid,
      p_report_id uuid,
      p_action text,
      p_reason text
    )
    RETURNS TABLE(applied boolean, new_status text)
    LANGUAGE plpgsql
    SECURITY DEFINER
    SET search_path = pg_catalog, safety, admin
    AS $$
    DECLARE
      now_at timestamptz := clock_timestamp();
      mapped_status text;
    BEGIN
      IF NOT EXISTS (
        SELECT 1
          FROM admin.case_assignments ca
         WHERE ca.case_ref = p_report_id
           AND ca.assigned_admin_id = p_admin_id
           AND ca.case_kind = 'safety'
      ) THEN
        INSERT INTO admin.case_access_audits(
          id, admin_principal_id, session_id, action, case_ref, outcome, reason, occurred_at
        ) VALUES (
          gen_random_uuid(), p_admin_id, p_session_id,
          'safety.action.' || p_action, p_report_id, 'denied', 'not_assigned', now_at
        );
        RETURN QUERY SELECT false, NULL::text;
        RETURN;
      END IF;

      mapped_status := CASE p_action
        WHEN 'restrict_content' THEN 'restricted'
        WHEN 'restrict_access' THEN 'restricted'
        WHEN 'dismiss' THEN 'dismissed'
        WHEN 'escalate' THEN 'escalated'
        ELSE 'open'
      END;

      UPDATE safety.safety_reports
         SET status = mapped_status
       WHERE id = p_report_id;

      INSERT INTO safety.moderation_actions(
        id, report_id, admin_principal_id, action, reason, created_at
      ) VALUES (
        gen_random_uuid(), p_report_id, p_admin_id, p_action, p_reason, now_at
      );

      INSERT INTO admin.case_access_audits(
        id, admin_principal_id, session_id, action, case_ref, outcome, reason, occurred_at
      ) VALUES (
        gen_random_uuid(), p_admin_id, p_session_id,
        'safety.action.' || p_action, p_report_id, 'allowed', 'moderated', now_at
      );

      RETURN QUERY SELECT true, mapped_status;
    END;
    $$""")

    for fn in (
        "put_block(uuid,uuid,uuid)",
        "delete_block(uuid,uuid)",
        "list_blocks(uuid,integer)",
        "create_report(uuid,uuid,text,uuid,text)",
        "get_own_report(uuid,uuid)",
        "has_accepted_terms(uuid)",
    ):
        op.execute(f"REVOKE ALL ON FUNCTION safety.{fn} FROM PUBLIC")
        op.execute(f"GRANT EXECUTE ON FUNCTION safety.{fn} TO api")

    op.execute("REVOKE ALL ON FUNCTION safety.is_blocked(uuid,uuid) FROM PUBLIC")
    op.execute("GRANT EXECUTE ON FUNCTION safety.is_blocked(uuid,uuid) TO api, worker")
    op.execute("REVOKE ALL ON FUNCTION safety.escalate_if_overdue(uuid) FROM PUBLIC")
    op.execute("GRANT EXECUTE ON FUNCTION safety.escalate_if_overdue(uuid) TO worker")

    for fn in (
        "list_assigned_safety_cases(uuid)",
        "get_assigned_safety_case(uuid,uuid)",
        "apply_moderation_action(uuid,uuid,uuid,text,text)",
    ):
        op.execute(f"REVOKE ALL ON FUNCTION safety.{fn} FROM PUBLIC")
        op.execute(f"GRANT EXECUTE ON FUNCTION safety.{fn} TO restricted_admin")


def downgrade() -> None:
    if os.getenv("APP_ENV") != "test":
        raise RuntimeError("disposable test database only")
    for fn in (
        "apply_moderation_action(uuid,uuid,uuid,text,text)",
        "get_assigned_safety_case(uuid,uuid)",
        "list_assigned_safety_cases(uuid)",
        "escalate_if_overdue(uuid)",
        "get_own_report(uuid,uuid)",
        "create_report(uuid,uuid,text,uuid,text)",
        "has_accepted_terms(uuid)",
        "is_blocked(uuid,uuid)",
        "list_blocks(uuid,integer)",
        "delete_block(uuid,uuid)",
        "put_block(uuid,uuid,uuid)",
    ):
        op.execute(f"DROP FUNCTION safety.{fn}")
    for name in ("moderation_actions", "safety_reports", "user_blocks"):
        op.drop_table(name, schema="safety")
    op.execute("DROP SCHEMA safety")
