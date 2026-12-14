# Database ownership and invariants

## PLANNED (from PRD)

Source: `01_PRD_NOTES.md` Part 3 and `02_STEP_DIGESTS.md` DATABASE entries. Use composite circle references for cross-circle protection, unique owner and client UUID for retained log effects, central deletion filters and no binary proof. Status compares the planned families with `backend/migrations/versions/` and `backend/app/core/`, not a live database.

| Family and intended records | Step and roadmap status | Schema coverage |
| --- | --- | --- |
| Principals, users, sessions, refresh tokens, zone periods | S10–12, S15 PRESENT_WITH_RECORDED_EVIDENCE (`s10_001`–`s12_001`, `s15_001`) | INSTALLED (`identity.*`, `sessions.*`, `profile.{zone_periods,day_boundaries,week_zone_snapshots}`) |
| Circles, membership periods, requests, ownership offers | S18–19 PRESENT_WITH_RECORDED_EVIDENCE (`s18_001`–`s19_001`) | INSTALLED (`circles.{circles,membership_periods,join_requests,ownership_offers}`) |
| Blocks, reports and admin cases | S16–17 PRESENT_WITH_RECORDED_EVIDENCE (`s16_001`–`s17_001`) | INSTALLED (`admin.*`, `safety.{user_blocks,safety_reports,moderation_actions}`) |
| Outbox, inbox, device bindings, messages, reactions | S06, S22 PRESENT_WITH_RECORDED_EVIDENCE (`s06_001`, `s22_001`). S25 BLOCKED_BY_OPEN_DECISION. S23 NOT_STARTED | PARTIAL, outbox + `notifications.{notification_prefs,inbox_items}` |
| Goals, revisions, dated instances, activity logs | S27 BLOCKED_BY_OPEN_DECISION. S28 NOT_STARTED | PLANNED |
| Contracts, scopes, assignments, quotas | S32, S34, S37 BLOCKED_BY_OPEN_DECISION | PLANNED |
| Device observations, leases, intervention queue | S35 BLOCKED_BY_OPEN_DECISION. S36, S39–40 NOT_STARTED | PLANNED |
| Challenges, attempts, submissions, outcomes, disputes | S44, S53 BLOCKED_BY_OPEN_DECISION. S48, S51 NOT_STARTED | PLANNED |
| Media intents, assets, grants, purge tasks | S46 BLOCKED_BY_OPEN_DECISION. S47, S49 NOT_STARTED | PLANNED |
| Credit entries, member days, weeks, XP, badges, teams and rosters | S56 BLOCKED_BY_OPEN_DECISION. S57–59 NOT_STARTED | PLANNED |
| Rituals, occurrences, check-ins | S62 BLOCKED_BY_OPEN_DECISION | PLANNED |
| Retention and erasure journal | S63 BLOCKED_BY_OPEN_DECISION. S64–65 NOT_STARTED | PLANNED |

## OBSERVED IN REPO

### Installed schema definitions

All paths below are source evidence. INSTALLED means defined by migrations. The connected database revision was not inspected. The static chain under `backend/migrations/versions/` has one candidate head. Every file defines a test-only downgrade.

| Revision file | Parent | Owner and status | Reverse order within revision |
| --- | --- | --- | --- |
| s04_001.py | none | S04 PRESENT_WITH_RECORDED_EVIDENCE | Empty infra namespace with RESTRICT |
| s05_001.py | s04_001 | S05 PRESENT_WITH_RECORDED_EVIDENCE | Mutation keys then audit events |
| s06_001.py | s05_001 | S06 PRESENT_WITH_RECORDED_EVIDENCE | View, routines, audit policy, receipts, jobs, events |
| s07_001.py | s06_001 | S07 PRESENT_WITH_RECORDED_EVIDENCE | Safety routines then buckets. Owner rehearsal recorded in `quality/evidence/S07.txt` |
| s10_001.py | s07_001 | S10 PRESENT_WITH_RECORDED_EVIDENCE | Identity `SECURITY DEFINER` routines, `identity.{otp_challenges,terms_acceptances,users,principals}` with `FORCE RLS`, and `identity` schema (`quality/evidence/S10.txt`) |
| s11_001.py | s10_001 | S11 PRESENT_WITH_RECORDED_EVIDENCE | Sessions `SECURITY DEFINER` routines, `sessions.{login_failures,refresh_tokens,sessions}` with `FORCE RLS`, `ix_refresh_tokens_live_successor`, and `sessions` schema (`quality/evidence/S11.txt`) |
| s12_001.py | s11_001 | S12 PRESENT_WITH_RECORDED_EVIDENCE | Recovery `SECURITY DEFINER` routines, `identity.reset_grants` with `FORCE RLS`, and `ck_otp_challenges_purpose` updated for `password_reset` (`quality/evidence/S12.txt`) |
| s15_001.py | s12_001 | S15 PRESENT_WITH_RECORDED_EVIDENCE | Profile `SECURITY DEFINER` routines, `profile.{week_zone_snapshots,day_boundaries,zone_periods}` with `FORCE RLS` and non-overlapping `tstzrange` exclusion constraint, and `profile` schema (`quality/evidence/S15.txt`) |
| s16_001.py | s15_001 | S16 PRESENT_WITH_RECORDED_EVIDENCE | Workforce admin `SECURITY DEFINER` routines (`restricted_admin` only), `admin.{admin_principals,role_bindings,admin_sessions,oidc_auth_states,case_assignments,case_access_audits}` with `FORCE RLS`, append-only audit trigger, and `admin` schema (`quality/evidence/S16.txt`) |
| s17_001.py | s16_001 | S17 PRESENT_WITH_RECORDED_EVIDENCE | Safety `SECURITY DEFINER` routines (`api`/`worker`/`restricted_admin`), `safety.{user_blocks,safety_reports,moderation_actions}` with `FORCE RLS`, unique active directed block index, bidirectional block indexes, and `safety` schema (`quality/evidence/S17.txt`) |
| s18_001.py | s17_001 | S18 PRESENT_WITH_RECORDED_EVIDENCE | Circles `SECURITY DEFINER` routines (`api`), `circles.{circles,membership_periods,join_requests}` with `FORCE RLS`, deferred leader-membership constraint trigger, and `circles` schema (`quality/evidence/S18.txt`) |
| s19_001.py | s18_001 | S19 PRESENT_WITH_RECORDED_EVIDENCE | Membership `SECURITY DEFINER` routines (`api`), `circles.ownership_offers` with `FORCE RLS`, unique live offer index, and DB capacity guard trigger `trg_membership_capacity_guard` (`quality/evidence/S19.txt`) |
| s22_001.py | s19_001 | S22 PRESENT_WITH_RECORDED_EVIDENCE | Notifications `SECURITY DEFINER` routines (`api`/`worker`), `notifications.{notification_prefs,inbox_items}` with `FORCE RLS`, unique `(principal_id,event_id,category)`, and `notifications` schema (`quality/evidence/S22.txt`) |

Each row inherits its revision status and migration path above. S05 columns come from `backend/app/core/security/schema_v1.py`, S06 from `backend/app/core/outbox/schema_v1.py`, S07 from `backend/app/core/limits/schema_v1.py`. All six infra tables enable and force RLS. No soft-delete columns or circle references apply. All fields required unless marked ?. U denotes UUID, T timestamptz, V(n) varchar. Both S05 tables share actor_id U, operation V(64), scope U, created_at T and operation pattern `^[a-z][a-z0-9_.]{0,63}$`.

| Owner / revision / table | Other columns and types | Keys and checks | Secondary indexes and policies |
| --- | --- | --- | --- |
| Security s05_001 audit_events | id U, resource_id U?, outcome V(12) | PK id. Unique id, actor_id, operation, scope, resource_id together. Outcome applied, replayed, denied or conflict. No FK. | ix_audit_scope(actor_id,operation,scope,created_at), ix_audit_retention(created_at). events_scope, reader, retention, S06 queue_audit |
| Idempotency s05_001 mutation_keys | key U, digest bytea, resource_id U, event_id U, expires_at T | PK actor_id, operation, scope, key. Deferred FK event_id, actor_id, operation, scope, resource_id to the audit unique tuple. 32-byte digest. Expiry at least 72 h after creation. | ix_mutation_expiry(expires_at), ix_mutation_event(event_id). keys_scope, expired |
| Outbox s06_001 outbox_events | event_id U, stream U, seq bigint, kind V(64), resource_id U, version bigint, occurred_at T | PK event_id. Unique stream, seq. Both numbers positive. Same identifier pattern as operation. No FK. | ix_events_age(occurred_at). queue_owner |
| Worker s06_001 jobs | id U, event_id U, kind V(64), scope U, due_key U, due T, state V(12), attempt smallint, token U?, expires T?, closed T? | PK id. Event FK cascades from outbox_events. Unique (kind,scope,due_key) and (kind,event_id). Identifier pattern, attempt 0–8. State scheduled, ready, leased, done, dead or revoked. Token and expiry iff leased. Closed iff done or revoked. | ix_jobs_due(state,due,id), ix_jobs_expiry(expires), ix_pending_events(event_id,state). queue_owner |
| Worker s06_001 handler_receipts | handler V(64), event_id U, received_at T | PK both identifiers. Same pair cascades from jobs(kind,event_id). No extra check. | PK only. queue_owner |
| Admission s07_001 safety_limit_buckets | bucket bytea, operation V(32), hits smallint, expires_at T | PK bucket, operation. 32 bytes, positive smallint hits. Only safety.revoke, safety.exit or safety.delete. No FK. | ix_safety_expiry(expires_at). safety_owner |

S04–07 role sources are `ops/compose/bootstrap.sql`, `backend/migrations/env.py`, the revisions above and `backend/app/core/security/context.py`. Migrator assumes non-login rise_owner. API, worker and restricted_admin are non-owner logins without superuser or BYPASSRLS. Scoped API and worker reads and column-limited inserts require transaction-local actor, operation and scope. Restricted admin has scoped audit reads. Non-login rise_purge has expiry and age-restricted deletes. Queue and safety owner policies permit owner procedures. API may enqueue and consume safety, worker may enqueue, manage the queue and expire safety rows. Worker and restricted admin see queue_status. Only rise_purge can purge closed events. Queue management has a constrained audit insert policy.

### Drift

S07 PRESENT_WITH_RECORDED_EVIDENCE. In `backend/migrations/versions/s07_001.py`, lock the bucket before reading the shared volatile `infra.decision_time()` helper. Use that single fresh database instant for expiry, capacity and retry delay. The owner-run contention test is recorded in `quality/evidence/S07.txt`.

---

## Historical implementation records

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

## S07 candidate s07_001 after s06_001

The sole new table is `infra.safety_limit_buckets`. Its primary key combines a 32-byte HMAC and an allowlisted safety operation. Hits are positive smallints. 120 per actor per safety operation per minute is a provisional engineering assumption. Set `SAFETY_LIMIT_PER_MINUTE` explicitly and consistently across public API replicas. Validate at S67 load testing. A timestamptz expiry has an index. There are no raw addresses, subject columns, payloads or identity foreign keys. These transient counters cannot award business effects.

The API can execute `infra.take_safety(uuid,bytea,integer)` with matching transaction-local actor, subject scope and safety operation. The last argument comes from server configuration. A conflict-safe insert and row-lock loop handles concurrent cleanup. The locked decision starts or resets a 60-second window, increments below capacity or returns the remaining seconds rounded up. Only the worker can call `infra.expire_safety()` to delete up to 100 expired rows with SKIP LOCKED. Expired rows stop limiting even when cleanup lags. Both routines use a fixed pg_catalog search path. The non-login owner has the only forced RLS policy. Runtime roles receive no table access.

Earlier offline generation covered revision 1 only. The revision 2 Windows run covered PostgreSQL grants, fresh and populated upgrade, drift, expiry and rollback. Downgrade is test-only and drops all three functions before the table. Preserve migrated databases and repair forward elsewhere.

## S08 local Room v2

No PostgreSQL, Alembic or server ownership change. `PrivateStore.kt` declares Room version 2 in rise-intents.db. Version 1 is an unindexed synthetic baseline for a migration rehearsal. No released Room database existed before S08. Migration 1 to 2 adds index_operations_generation_state(generation,state). Fresh creation uses version 2. No destructive fallback or downgrade is registered. The generated export target is `android/app/schemas/dev.risecircle.shell.core.storage.PrivateStore/2.json`. The owner verified schema stability, populated upgrade, reopen and separate-process recovery on API 37.

| operations column | Invariant |
| --- | --- |
| id TEXT | Required UUID primary key and mutation identity |
| generation TEXT | Required opaque account generation |
| state TEXT | Required. Application transitions pending to sending via a conditional update, then confirmed, failed or unknown. Cancellation before send can return to pending. |
| sealedMetadata BLOB | Required. AES-GCM IV and ciphertext with tag for the source reference |

Room insert precedes unique scheduling. Reattaching after process loss reschedules pending rows and moves interrupted sends to unknown. A future owner must resolve unknown states against authorized server truth before any new attempt. Account switching cancels tagged work and removes old records and keys. No raw payload, credential, proof or signed URL belongs here.

## S09 migration matrix and pooled RLS isolation - PASS (owner-run Windows verification)

No persistent Alembic revision or Room schema version changed (`s07_001` and Room v2 remain the sole heads). `quality/e2e/foundation/stack.py` rehearsed `s04_001` -> `s05_001` -> populated `s06_001` -> `head` -> downgrade `s06_001` -> `head` + `alembic check` on disposable PostgreSQL 17.6-bookworm, and created disposable test-only tables `public.foundation_records` (with `ENABLE`/`FORCE ROW LEVEL SECURITY` scoped by `rise.actor`) and `public.foundation_effects`. Backend verification confirmed null/missing actor denials, zero tenant crossover, and zero RLS actor carryover across pooled `Database("api")` backend PIDs (`verify_pooled_isolation`). Emulator-driven transaction assertions run under `emulator_session.py` during the owner Windows run.
