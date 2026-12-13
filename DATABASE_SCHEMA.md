# Database ownership and invariants

## Installed

At S01 the only backend module is `app/core/config.py`. No database dependency, connection, schema, table, role, migration or seed exists. The reader has no persistence or transaction. Migration IDs, drift checks, data upgrade and rollback SQL are inapplicable.

## Planned model

PostgreSQL 17 is the exclusive relational store. Only Alembic may evolve its schema. SQLAlchemy 2 async and psycopg 3 are planned.

| Relationship | Constraint to preserve |
| --- | --- |
| Principal → sessions | Derive the actor from live server identity. |
| Memberships → grants and scopes → actions | Check the current object, membership and consent within the action boundary. |
| Goals → dated instances → logs | Persist UTC instants and attribute local dates with the applicable IANA timezone. |
| Attempts → media or log evidence → result revisions | Delete proof irreversibly. Preserve the distinction between verified and unreviewed outcomes. |
| Result revisions → scored days → weekly rosters | Prevent duplicate credit. Unknown measurements remain unknown. |

Use UUID primary keys, real foreign keys, check constraints and indexed scoped uniqueness. Services own transactions and set the server-verified actor transaction-locally. Isolate runtime roles, enforce forced row-level security and deny absent or stale context. Reset actor state on connection return. No external calls inside transactions.

Require a single root and one parent per later revision, one head and explicit rollback. Verify fresh and populated upgrades, drift, role isolation and safe downgrade/re-upgrade or rehearsed restore on real PostgreSQL. Record revision IDs and evidence here when installed.

## S02 storage boundary

No schema or persistence change. No Room database, backend model, migration ID or SQL rollback applies. The API 37 process-kill check restored a synthetic draft under a new PID. Saved instance state carries no authority over identity, consent or server records.

## S03 HTTP boundary

No domain data, connection, migration ID or schema delta. The health registry has no database probe. Cursor signing and version comparison perform no persistence. Future write deduplication, conflict checks and delivery records must share the owning service transaction. No durable idempotency store exists yet.

## S04 verified disposable baseline

Alembic s04_001 has no parent. PostgreSQL 17 only. Bootstrap provisions cluster roles and privileges in a fresh isolated database. Alembic owns public.alembic_version and creates the empty infra namespace. No domain tables or row data exist. FK, check, index, FORCE RLS and retention policies must accompany applicable table revisions. The metadata table is owner-only. No runtime role gets DDL or BYPASSRLS. Test rollback drops only an empty infra with RESTRICT. Never downgrade live data to recover a binary.

Lock in order by sorted principal IDs, circle, memberships, grant, aggregate, attempt, asset, balance and outbox. READ COMMITTED requires locked recheck or expected version. Never perform external I/O under locks. Expand, deploy compatible binaries, perform resumable backfill, verify, then obtain separate contraction approval. Review every revision and reject multiple heads. No automatic schema creation.

## S05 candidate s05_001 after s04_001

infra.audit_events records UUID event, opaque subject, operation, scope, outcome, optional reference and UTC instant. infra.mutation_keys uses primary key (actor_id, operation, scope, key), 32-byte HMAC, resource UUID, creation and expiry at least 72 hours apart. A deferred composite FK binds the receipt to the same event, subject, operation, scope and resource. There is no client identity FK. Indexes cover scoped audits, event references, expiry and retention.

Owner integration run verified one Alembic head, RLS catalog state, forced RLS, missing and cross actor isolation, concurrent duplicate serialization, changed payload conflict, revoked access denial, write failure rollback, role denials and purge restrictions. Both tables require enabled and forced RLS. Permanent review must compare policy grants, USING and WITH CHECK, role attributes and catalog flags against real access tests. No definer functions. Purge expired keys first, then unreferenced events older than both 72 hours and an explicitly authorized rise.purge_before cutoff. No purge schedule is approved. Only disposable test databases may downgrade. Preserve live receipts and use forward fixes.

## S06 candidate s06_001 after s05_001

infra.outbox_events has a UUID primary key and unique stream/sequence. infra.jobs references its event and uniquely identifies both kind/scope/due_key and kind/event_id. State checks tie lease fields to leased rows and close timestamps to done or revoked jobs. Indexes support due claims, expiry, age and pending event lookups. infra.handler_receipts has a composite handler/event key referencing jobs. All three tables require forced RLS.

The queue_status view exposes job state, attempt and timing without tokens. Only rise_purge may invoke purge_events with an approved cutoff at least 72 hours old. Up to 100 old events whose jobs all closed before cutoff are deleted with dependent jobs and receipts. Retention must exceed all replay windows. Pending and dead jobs remain obligations. No automatic purge. Only disposable test databases may downgrade. Forward repair is required elsewhere.
