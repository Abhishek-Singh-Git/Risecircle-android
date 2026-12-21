# S71 PITR Restore, Rollback & Erasure-Replay Runbook

- **Status:** `DRAFT / OFFLINE PREP` (disposable staging restore drill requires `P3`)
- **Targets (`D22` APPROVED 2026-12-21):** API RTO **≤ 60 min**, DB RPO **≤ 15 min**, max backup expiry **35 days** (`D21`).

## Isolated Restore Drill Procedure
1. Provision a **disposable, restore-only** encrypted RDS PostgreSQL 17.6 instance in `ap-south-1` (zero public access, zero live provider egress).
2. Restore encrypted PITR snapshot to the target timestamp.
3. **Before enabling any reads or workers:**
   - Block old outbox dispatch (`infra.outbox_events` / disable worker ingress).
   - Revoke all live sessions/refresh tokens from restored snapshot.
   - **Replay the independent erasure journal** (`erasure.erasure_requests` / `erasure.erasure_journal`) so no tombstoned principal reappears.
4. Verify:
   - Row counts, `FORCE RLS`, FK integrity, aggregates, and zero resurrected proof media objects.
   - `alembic check` clean; compatible `N-1` API against expanded schema.
5. Record measured **RTO** and **RPO** with sanitized artifacts (zero PII).
6. Tear down **only** the named disposable restore resources.
