"""Durable delivery. Only bounded routines cross the queue privilege boundary."""

import os

import sqlalchemy as sa
from alembic import op

from app.core.db.runtime import metadata
from app.core.outbox.schema_v1 import tables

revision = "s06_001"
down_revision = "s05_001"

ROUTINES = {
    "enqueue(uuid,uuid,bigint,text,uuid,bigint,timestamptz,text[],uuid,timestamptz)": """
CREATE FUNCTION infra.enqueue(e uuid,s uuid,n bigint,k text,r uuid,v bigint,t timestamptz,
 handlers text[],bucket uuid,d timestamptz) RETURNS boolean LANGUAGE plpgsql
SECURITY DEFINER SET search_path=pg_catalog AS $$
BEGIN
 IF nullif(current_setting('rise.actor',true),'') IS NULL OR
    nullif(current_setting('rise.operation',true),'') IS NULL OR
    current_setting('rise.scope',true) IS DISTINCT FROM s::text OR
    coalesce(cardinality(handlers),0) NOT BETWEEN 1 AND 64 THEN
   RAISE EXCEPTION 'invalid enqueue context' USING ERRCODE='42501';
 END IF;
 INSERT INTO infra.outbox_events VALUES(e,s,n,k,r,v,t) ON CONFLICT(event_id) DO NOTHING;
 IF NOT FOUND THEN
   IF NOT EXISTS(SELECT FROM infra.outbox_events WHERE event_id=e AND stream=s AND seq=n
       AND kind=k AND resource_id=r AND version=v AND occurred_at=t)
     OR (SELECT array_agg(kind::text ORDER BY kind) FROM infra.jobs
       WHERE event_id=e AND due_key=bucket) IS DISTINCT FROM
       (SELECT array_agg(x ORDER BY x) FROM unnest(handlers) AS x)
   THEN RAISE EXCEPTION 'event conflict'; END IF;
   RETURN false;
 END IF;
 INSERT INTO infra.jobs(id,event_id,kind,scope,due_key,due)
 SELECT gen_random_uuid(),e,x,s,bucket,d FROM unnest(handlers) AS x;
 RETURN true;
END $$""",
    "schedule()": """
CREATE FUNCTION infra.schedule() RETURNS integer LANGUAGE plpgsql
SECURITY DEFINER SET search_path=pg_catalog AS $$
DECLARE total integer;
BEGIN
 IF NOT pg_try_advisory_xact_lock(6100000000+floor(extract(epoch FROM now())/60)::bigint)
 THEN RETURN 0; END IF;
 WITH batch AS (SELECT id FROM infra.jobs WHERE state='scheduled' AND due<=now()
 ORDER BY due,id LIMIT 100 FOR UPDATE SKIP LOCKED)
 UPDATE infra.jobs j SET state='ready' FROM batch b WHERE j.id=b.id;
 GET DIAGNOSTICS total=ROW_COUNT;
 RETURN total;
END $$""",
    "claim()": """
CREATE FUNCTION infra.claim() RETURNS TABLE(job uuid,lease uuid,handler text,tries integer,
 event_id uuid,stream uuid,seq bigint,kind text,resource_id uuid,
 version bigint,occurred_at timestamptz)
 LANGUAGE sql SECURITY DEFINER SET search_path=pg_catalog AS $$
 WITH candidate AS (
   SELECT j.id FROM infra.jobs j
   WHERE (j.state='ready' AND j.due<=now()) OR (j.state='leased' AND j.expires<=now())
   ORDER BY j.due,j.id LIMIT 1 FOR UPDATE SKIP LOCKED
 ), taken AS (
 UPDATE infra.jobs j SET
   state=CASE WHEN j.attempt=8 THEN 'dead' ELSE 'leased' END,
   token=CASE WHEN j.attempt<8 THEN gen_random_uuid() END,
   expires=CASE WHEN j.attempt<8 THEN clock_timestamp()+interval '30 seconds' END,
   attempt=least(j.attempt+1,8)
 FROM candidate c WHERE c.id=j.id RETURNING j.*)
 SELECT a.id,a.token,a.kind::text,a.attempt,e.event_id,e.stream,e.seq,e.kind::text,
 e.resource_id,e.version,e.occurred_at FROM taken a
 JOIN infra.outbox_events e ON e.event_id=a.event_id WHERE a.state='leased'
$$""",
    "settle(uuid,uuid,text,integer)": """
CREATE FUNCTION infra.settle(j uuid,f uuid,action text,delay integer)
 RETURNS boolean LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog AS $$
DECLARE item infra.jobs%ROWTYPE;
BEGIN
 SELECT * INTO item FROM infra.jobs WHERE id=j AND token=f AND state='leased' FOR UPDATE;
 IF NOT FOUND OR item.expires<=clock_timestamp() THEN RETURN false; END IF;
 IF action='heartbeat' THEN
   UPDATE infra.jobs SET expires=clock_timestamp()+interval '30 seconds' WHERE id=j;
 ELSIF action='finish' THEN
   INSERT INTO infra.handler_receipts(handler,event_id) VALUES(item.kind,item.event_id);
   UPDATE infra.jobs SET state='done',token=NULL,expires=NULL,closed=now() WHERE id=j;
 ELSIF action='fail' AND delay BETWEEN 1 AND 300 THEN
   UPDATE infra.jobs SET state=CASE WHEN attempt=8 THEN 'dead' ELSE 'ready' END,
     token=NULL,expires=NULL,due=clock_timestamp()+make_interval(secs=>delay) WHERE id=j;
 ELSE RETURN false;
 END IF;
 RETURN true;
END $$""",
    "manage(uuid,text)": """
CREATE FUNCTION infra.manage(j uuid,action text) RETURNS boolean LANGUAGE plpgsql
 SECURITY DEFINER SET search_path=pg_catalog AS $$
BEGIN
 IF current_setting('rise.operation',true) IS DISTINCT FROM 'jobs.'||action
   OR nullif(current_setting('rise.actor',true),'') IS NULL THEN RETURN false; END IF;
 UPDATE infra.jobs SET state=CASE WHEN action='redrive' THEN 'ready' ELSE 'revoked' END,
   expires=NULL,token=NULL,attempt=0,due=now(),
   closed=CASE WHEN action='revoke' THEN now() END
 WHERE id=j AND scope::text=current_setting('rise.scope',true)
 AND ((action='redrive' AND state='dead') OR
      (action='revoke' AND state IN ('scheduled','leased','dead','ready')));
 IF NOT FOUND THEN RETURN false; END IF;
 INSERT INTO infra.audit_events(id,actor_id,operation,scope,outcome,resource_id)
 VALUES(gen_random_uuid(),current_setting('rise.actor')::uuid,'jobs.'||action,
 current_setting('rise.scope')::uuid,'applied',j);
 RETURN true;
END $$""",
    "purge_events(timestamptz)": """
CREATE FUNCTION infra.purge_events(cutoff timestamptz) RETURNS integer LANGUAGE plpgsql
 SECURITY DEFINER SET search_path=pg_catalog AS $$
DECLARE total integer;
BEGIN
 DELETE FROM infra.outbox_events WHERE event_id IN (
 SELECT e.event_id FROM infra.outbox_events e WHERE e.occurred_at<cutoff
 AND cutoff<=now()-interval '72 hours' AND NOT EXISTS
 (SELECT FROM infra.jobs j WHERE j.event_id=e.event_id AND
 (j.closed IS NULL OR j.closed>=cutoff)) LIMIT 100);
 GET DIAGNOSTICS total=ROW_COUNT;
 RETURN total;
END $$""",
}


def upgrade() -> None:
    for table in tables(sa.MetaData(naming_convention=metadata.naming_convention)):
        table.create(op.get_bind())
        name = "infra." + table.name
        op.execute("ALTER TABLE " + name + " ENABLE ROW LEVEL SECURITY")
        op.execute("ALTER TABLE " + name + " FORCE ROW LEVEL SECURITY")
        op.execute(
            "CREATE POLICY queue_owner ON " + name + " TO rise_owner USING (true) WITH CHECK (true)"
        )
    op.execute("""CREATE POLICY queue_audit ON infra.audit_events FOR INSERT TO rise_owner
      WITH CHECK (operation IN ('jobs.redrive','jobs.revoke')
      AND operation=current_setting('rise.operation',true)
      AND actor_id::text=current_setting('rise.actor',true)
      AND scope::text=current_setting('rise.scope',true) AND outcome='applied')""")
    for signature, body in ROUTINES.items():
        op.execute(body)
        role = "worker"
        if signature.startswith("enqueue"):
            role = "api, worker"
        elif signature.startswith("purge"):
            role = "rise_purge"
        op.execute("REVOKE ALL ON FUNCTION infra." + signature + " FROM PUBLIC")
        op.execute("GRANT EXECUTE ON FUNCTION infra." + signature + " TO " + role)
    op.execute("""CREATE VIEW infra.queue_status AS
       SELECT id,kind,state,attempt,due,expires FROM infra.jobs""")
    op.execute("GRANT SELECT ON infra.queue_status TO worker,restricted_admin")


def downgrade() -> None:
    if os.getenv("APP_ENV") != "test":
        raise RuntimeError("disposable test database only")
    op.execute("DROP VIEW infra.queue_status")
    for signature in ROUTINES:
        op.execute("DROP FUNCTION infra." + signature)
    op.execute("DROP POLICY queue_audit ON infra.audit_events")
    for name in ("handler_receipts", "jobs", "outbox_events"):
        op.drop_table(name, schema="infra")
