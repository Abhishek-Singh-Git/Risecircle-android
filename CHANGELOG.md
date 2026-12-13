# Changelog

## S06 - PASS (local)

Prepared PostgreSQL scheduling, durable outbox, receipts, registry checks and fenced worker delivery. Revision s06_001 passed local verification after naming the second unique constraint uq_jobs_kind_event_id. The UI draft is parked outside the Android build. No new package or public wire change. Preserve durable work across rollback. See [S06 evidence](quality/evidence/S06.txt).

## S05 - 13 December 2026 - PASS

Prepared server-scoped actor checks, append-only audit and UUID replay guards, migration s05_001 and PostgreSQL denial tests. No public route or dependency changes. Owner verification passed all 56 backend tests, 4 JVM tests and 7 emulator tests. PostgreSQL runtime roles, RLS, concurrent duplicate handling, rollback and outage tests passed. See evidence. Preserve prior records and use forward repair after live migration.

## S04 - 13 December 2026 - PASS

Prepared PostgreSQL 17 Compose bootstrap, isolated runtime roles, async transactions, timed readiness, Alembic s04_001 and disposable integration checks. No domain tables or wire changes. The owner run passed all 68 tests including real PostgreSQL migration, contention, role, rollback and outage checks. Preserve volumes and revert only S04 source changes if necessary.

## S03 - 13 December 2026 - PASS

Added separate FastAPI public and internal listeners, two private health checks, a closed v1 router, redacted request handling, signed cursors, normalized OpenAPI and Android decoder fixtures. The public API has no operations. No Android, database, migration or deployment change. The owner Windows run passed 56 Python, 4 JVM and 7 emulator tests plus background process restoration. See [evidence and rerun](quality/evidence/S03.txt). Revert the S03 HTTP code, pins, fixtures, test registrations and records together to restore S02.

## S02 - 13 December 2026 - PASS

Added the debug-only Kotlin/Compose shell, typed navigation, injectable runtime interfaces and lifecycle harness. Registered Android checks in the shared verifier and push/PR workflow. Pinned Espresso Core 3.7.0 for Android 17 instrumentation after six Compose failures. The rebuilt suite passed 39 tests and a separate background process-kill check. See [local evidence](quality/evidence/S02.txt). Hosted S02 results remain unverified.

Minimum API 29, compile and target 37. Tested on a Pixel 8 API 37 emulator. No backend, REST, schema, migration or deployment changes. Roll back the S02 shell, harness and workflow changes together while retaining S01 acceptance.

## S01 Â· 12 December 2026 Â· unreleased

The initial charter preceded backend work. S01 adds typed, immutable environment settings, secret-safe failure handling, pinned Python and uv tooling, a hash-locked development group and a shared local/CI verifier. Three suites cover the process environment, configuration and security denials. The Android and operational roots are reserved without service stubs.

Two clean Windows clones at `6233db2` each passed all 25 tests. Five deliberate faults were rejected. A restored clone passed again. The owner confirmed green hosted checks on main at `8f7ce96`. S01 passed. See [evidence](quality/evidence/S01.txt) and [status](IMPLEMENTATION_STATUS.md).

Compatibility is limited to the new developer interfaces. No existing project was replaced. There is no public API, schema delta, migration ID, infrastructure or live deployment. Revert the S01 commits in reverse order to recover the empty baseline. Leave unrelated files intact.
