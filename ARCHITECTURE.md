# Architecture

## 2026-12-14 | Android authentication and Hilt

`SessionManager(authApi, protectedApi, vault, cleaner, threads)` separates public authentication and refresh (`AuthApi`) from bearer-protected profile and logout calls (`ProtectedAuthApi`). Both interfaces live in `AuthTransport.kt`.

`PushModule`, `SupportModule` and `InterventionsModule` provide the respective Retrofit APIs through Hilt. For CirclesApi, PushApi, SupportApi and InterventionsApi, `sessions.withAuthenticatedCall` supplies the raw access token to the callback. The repository formats `"Bearer $token"` for each request, including retries.

## PLANNED (from PRD)

`01_PRD_NOTES.md` Part 2 specifies one Android module and a modular Python monolith with separate workers. Android routes and screens send actions to a ViewModel and observe state. Repositories own transport and storage. Backend routers validate schemas and call transaction-owning services, then repositories or narrow ports. See the first column below for planned locations.

## OBSERVED IN REPO

| Planned component | Source and actual layout | Step and status |
| --- | --- | --- |
| Android Kotlin, Compose, Hilt | `android/settings.gradle.kts` includes only :app. `android/gradle/libs.versions.toml` selects Kotlin 2.3.20, Compose BOM 2026.03.00, AGP 9.1.1, Hilt 2.59.2, SDK 29–37. `android/gradle/wrapper/gradle-wrapper.properties` pins Gradle 9.3.1 with SHA-256. | S02 PRESENT_WITH_RECORDED_EVIDENCE |
| Android core and features | Under `android/app/src/main/kotlin/dev/risecircle/shell/`, `MainActivity.kt` hosts `core/navigation/AppGraph.kt` (`RiseTheme`). `core/ui/` hosts `RiseTheme`, `RiseComponents`, and `Lab`. `core/session/` owns Keystore `SessionVault` and single-flight `SessionManager`. `feature/auth/` owns sign-in, signup, OTP, password recovery, and `/v1/me` profile. `feature/circles/` and `feature/safety/` own circle creation, join requests, roster, transfer, disband, secret rotation, reporting, and blocking. | S02, S13 PRESENT_WITH_RECORDED_EVIDENCE; S20 PARTIAL |
| Retrofit, OkHttp, Room, Keystore, DataStore and WorkManager | `android/app/src/main/kotlin/dev/risecircle/shell/core/` now contains network, storage and sync. The manifest requests INTERNET. | S08 PRESENT_WITH_RECORDED_EVIDENCE |
| Python 3.12, FastAPI and REST | `.python-version`, `backend/pyproject.toml`, `backend/uv.lock` select Python 3.12.16, FastAPI 0.168.0, Uvicorn 0.56.0, Pydantic 2.14.4. `backend/app/main.py`, `backend/app/core/http/` and `contracts/` provide private probes and public schema. | S01, S03 PRESENT_WITH_RECORDED_EVIDENCE |
| PostgreSQL 17, async SQLAlchemy, psycopg, Alembic | `ops/compose/compose.yaml` selects 17.6-bookworm. `backend/uv.lock` selects 2.1.10, 3.3.10 and 1.20.1 respectively. `backend/alembic.ini` and `backend/migrations/versions/` own DDL. | S04 PRESENT_WITH_RECORDED_EVIDENCE |
| Service transactions and workers | `backend/app/core/idempotency/guard.py` scopes policy and effect callbacks to one transaction. `backend/app/core/outbox/events.py` takes its caller's session. `backend/app/jobs/{__main__,queue,registry}.py` handle scheduling and delivery. | S05–06 PRESENT_WITH_RECORDED_EVIDENCE |
| Redis and Upstash | `backend/app/adapters/redis/windows.py`, `backend/app/core/limits/`, `backend/uv.lock`, `ops/compose/compose.yaml`. Client 8.2.0, server 7.4.12-bookworm. No provider evidence in `quality/evidence/S07.txt`. | S07 PRESENT_WITH_RECORDED_EVIDENCE |
| Domains, admin, SES, FCM, WebSocket and private S3 | `backend/app/domains/identity/` (S10) & `backend/app/domains/identity/recovery/` (S12), `backend/app/domains/sessions/` & `backend/app/core/security/jwt.py` (S11), `backend/app/core/time/civil.py`, `backend/app/domains/profile/`, `backend/app/jobs/boundaries/processor.py` (S15), `backend/app/admin/` & `backend/app/core/audit/port.py` (S16), `backend/app/domains/safety/`, `backend/app/admin/safety/`, `backend/app/jobs/safety/processor.py` (S17), `backend/app/domains/circles/` & `backend/app/domains/circles/membership/`, `backend/app/core/authorization/circles.py`, `backend/app/jobs/membership/processor.py` (S18–19), `backend/app/domains/notifications/` & `backend/app/jobs/notifications/processor.py` (S22), `backend/app/adapters/mail/{port,smtp,ses}.py` (Mailpit SMTP + boto3 SESv2), `backend/app/jobs/email/otp.py`, `backend/app/jobs/sessions/invalidation.py`. `pyjwt==2.15.1`, `cryptography==51.0.1`, `argon2-cffi==25.1.0`, `email-validator==2.4.0`, `boto3==1.44.23`, `tzdata==2026.6`, `authlib==1.9.11`, `jinja2==3.1.6`, `httpx==0.29.0` in `backend/uv.lock`. `ops/compose/compose.yaml` includes `axllent/mailpit:v1.24.1`; `ops/compose/admin/test_idp.py` provides local test OIDC IdP. No FCM, WebSocket, or private S3 yet. | S10–12, S15–19, S22 PRESENT_WITH_RECORDED_EVIDENCE. S46 BLOCKED_BY_OPEN_DECISION. S23–24 NOT_STARTED |
| Verification and operations | `backend/tests/` has smoke, unit, security, contracts, jobs and integration. `quality/` has fixtures, evidence, bootstrap, instrumentation parser, and `e2e/foundation/`. `scripts/` has verify, android_verify.py, verify-s02.ps1, verify-s08.ps1 and verify-s09.ps1. Only checks.yml in `.github/workflows/`. Only Compose in `ops/`. | S01–09 PRESENT_WITH_RECORDED_EVIDENCE. S67 BLOCKED_BY_OPEN_DECISION. S68–69 NOT_STARTED |

### Deviations and decision records

- S02 NOT_IN_PRD supplementary material in `ui-draft/` and `design/` sits outside the module. `DESIGN.md`, `AGENTS.md` and `ui-draft/README.md` document the owner exception. The three numbered root reference files serve this audit. Local caches and environments are outside the application tree.
- S08 closed the S02 dependency gap for the tested debug graph. See android/app/gradle.lockfile, android/gradle/verification-metadata.xml and quality/evidence/S08.txt.
- S07 PRESENT_WITH_RECORDED_EVIDENCE. `backend/app/core/db/runtime.py` now uses `retry_delay(attempt)` with full jitter from zero through 50 ms and then 100 ms. Only idempotent transactions with SQLSTATE 40001 or 40P01 are eligible. Three attempts maximum. Sleep occurs after transaction exit.
- S01 PRESENT_WITH_RECORDED_EVIDENCE. `AGENTS.md` defers hosted runs and `.github/workflows/checks.yml` is manual only. `docs/decisions/.gitkeep` is the sole entry. No ADRs or dated D/C approvals found. None is required for S01–07 by `02_STEP_DIGESTS.md`.
- S02–06 PRESENT_WITH_RECORDED_EVIDENCE. No SQL in Compose, public domain route bypass, repository commit or cross-domain table coupling was visible in the paths above. The product layers are absent, so their separation remains unverified.

---

## Historical implementation records

## S01 boundary

The initial charter preceded all code. At S01 the only application module was `backend/app/core/config.py`. It reads explicit settings into a frozen object and imports no service. Every call re-reads its input. No import-time settings, persistence or external side effects are required. Android was reserved for Gradle. The service, app and infrastructure below are plans. Pin other tools at first use only. There are no decision entries under `docs/decisions/`.

| Installed repository interface | Version or responsibility |
| --- | --- |
| `.python-version`, `backend/pyproject.toml` | CPython 3.12.16, uv 0.13.15, pytest 9.2.0, Ruff 0.17.7 and mypy 2.4.1. Git 2.55.0.windows.3 was already installed. |
| `quality/uv-bootstrap.txt`, `backend/uv.lock` | Hash-checked bootstrap and transitive wheels for Windows AMD64 and glibc Linux x86-64. Windows executed locally. The owner confirmed the Ubuntu workflow passed. |
| `scripts/verify`, `.github/workflows/checks.yml` | Disposable environment, mandatory checks, shared entry point. No deploy job. |
| `backend/tests/`, `quality/fixtures/environment.json` | Required smoke, unit and security cases. Fixture holds mode names only. |

No Gradle, FastAPI, PostgreSQL or infrastructure package has been installed by S01.

## Planned client

Use a single Kotlin/Jetpack Compose Gradle application in `android/app/src/main/kotlin/<namespace>/{core,feature}`. Isolate packages. Use Hilt, typed Navigation Compose and injected clocks. A ViewModel uses a repository, then Retrofit/OkHttp with Kotlin Serialization. Room holds replaceable account-scoped projections, DataStore holds preferences, Keystore protects secrets and WorkManager handles durable work.

Restore ordinary UI state after recreation. Reconstruct authoritative state from local projections and REST after process loss. Never save secrets or proof in state bundles. Keep uncertain authority closed. Kotlin types use PascalCase and members use lowerCamelCase.

## Planned server

Use a Python modular monolith under `backend/app/{core,domains,adapters,jobs,admin}`. FastAPI ASGI router → Pydantic v2 schema → service and transaction → repository. Services own transactions. Repositories never commit. Use injected clocks, SQLAlchemy 2 async with psycopg 3, PostgreSQL 17 and Alembic exclusively. Keep domain boundaries explicit. Use snake_case for Python members and modules, SQL and wire names.

Durable jobs and outbox workers use PostgreSQL. Upstash Redis handles admission and transient hint fanout. Native WebSocket hints follow commit. REST repairs lost or duplicate hints. Use FCM, SES, private S3 and separate workforce OIDC.

## Repository and operations plan

Use `contracts/` for schemas and examples, `backend/tests/` for backend suites, `quality/fixtures/` for synthetic cross-cutting examples, `scripts/` for verification, and `ops/` for operations. Reserve empty roots without service stubs.

Docker Compose is planned for local infrastructure. The owner runs repository checks locally. Hosted verification is deferred. Future P3-approved operations use Terraform, ECS/RDS, CloudWatch, OpenTelemetry and redacted Sentry. No infrastructure exists in S01.

## S02 Android shell - verified on API 37

A single debug application lives under `android/app/src/main/kotlin/dev/risecircle/shell/`. The development namespace is reversible. `ShellApplication` initializes Hilt. `MainActivity` hosts an injected typed graph with two real developer destinations, Lab and Details. No auth substitute or product destinations exist.

The Lab back-stack entry owns its Hilt ViewModel. The route collects immutable StateFlow with the lifecycle and hoists edit and retry actions. The loading, ready and error states describe a local clock read only. Each started lifecycle observes a key. Disposal removes its observer. The ViewModel guards duplicate starts across recomposition, re-entry and rotation, cancels replaced work and rejects stale results. After process loss a new owner checks again. No SharedFlow is necessary. Reserve it for expendable effects.

The counter in remember resets on recreation. The rememberSaveable counter and bounded SavedStateHandle draft are eligible for saved-state restoration. Never restore an identity, consent or decision from this state. Main owns UI state, Default runs diagnostic computation and IO is reserved for future blocking calls. The shell has none.

### Planned routing after feature validation

Signed out leads to identity and only after validation to Today. Signed-in destinations are Today, Circles, Challenges, Rankings and Profile. Today owns private wellbeing and recovery. Circles owns support, chat and rituals. Challenge attempts own evidence and appeals. Inbox is protected. Install routes only when their features exist. Recheck session and authorization before entering protected screens.

### Build inputs

The version catalog is `android/gradle/libs.versions.toml`. Gradle 9.3.1 and its wrapper have verified SHA-256 values. The local launcher is Temurin 17.0.20.1+1. Compile/target 37, min 29 and Build Tools 36.0.0 match the [AGP 9.1.1 compatibility table](https://developer.android.com/build/releases/agp-9-1-0-release-notes) and [Android 17 setup](https://developer.android.com/about/versions/17/setup-sdk). AGP uses built-in Kotlin with Compose and serialization plugins 2.3.20, KSP 2.3.6, Hilt 2.59.2 and AndroidX Hilt 1.3.0.

The catalog also pins Compose BOM 2026.03.00 including Material 3, Activity 1.13.0, Lifecycle 2.10.0, Navigation Compose 2.9.8, coroutines and coroutines-test 1.10.2, serialization core 1.9.0, JUnit 4.13.2, AndroidX test JUnit 1.3.0, runner 1.7.0, Turbine 1.2.1 and debug-only LeakCanary 2.14. The initial Windows debug build produced both APKs. Revision 3 strictly pins Espresso Core 3.7.0 for instrumentation because Compose UI Test 1.10.5 requested 3.5.0, which relies on legacy MessageQueue internals. See [Android 17 guidance](https://developer.android.com/about/versions/17/changes/messagequeue). The revised clean build and all seven emulator tests passed. Independent transitive checksum verification, other Android versions and physical devices remain outside this evidence. SDK repository packages such as emulator and platform-tools can change revision. The local inventory is in [S02 evidence](quality/evidence/S02.txt).

## S03 HTTP boundary

`backend/app/main.py` creates separate FastAPI applications. Each reads the existing environment boundary and an HTTP host setting. Public traffic goes to `create_app`. Only an isolated listener may use `create_internal_app`. They share request checks in `app/core/http/boundary.py`, DTOs and cursors in `wire.py`, and the public export in `contracts.py`. No import starts a server.

Each process starts unready. Its lifespan owns startup, cleanup in reverse order and a registry of installed readiness checks. No external adapters are installed. Startup and cleanup each have a ten-second budget. Readiness tasks share a two-second budget and failures cancel siblings. Caller cancellation propagates. Restart reconstructs state. Future services own one transaction per operation, separate sessions per task and delivery after commit. No database, outbox or remote client is connected here.

The S03 lock adds FastAPI 0.168.0, Uvicorn 0.56.0, Pydantic 2.14.4 and pydantic-settings 2.16.4. Test-only dependencies are HTTPX 0.29.0 and pytest-asyncio 1.5.0. Existing Python, uv and Android pins are unchanged.

## S04 persistence boundary

SQLAlchemy 2.1.10 async, psycopg binary 3.3.10, Alembic 1.20.1 and test-only Testcontainers 4.15.0. Local Docker CLI and Engine 29.7.2, Compose 5.3.1. Both database paths select postgres:17.6-bookworm. Testcontainers passed on the owner machine. Persistent Compose startup remains unverified. Per process pool 5 plus zero overflow, three-second acquisition, pre-ping. Budget total process count times five plus other concurrent consumers at no more than 75% of server capacity. Confirm before provisioning.

Services open Database.transaction() per request or task. Repositories take AsyncSession and never commit. Return connections on exception or cancellation. Database.run retries only explicitly idempotent whole commands for 40001 or 40P01, three attempts maximum. Deliver after commit. Read Database.metrics() for capacity, in_use and idle counts. The lifespan closes the pool. No Android changes.

## S05 transaction scope

Verified server context supplies an opaque subject, fixed operation and authorized UUID scope. A fresh service transaction sets all three locally. The guard takes a transaction advisory lock on the mutation identity and reads committed state in a subsequent statement. The policy must lock and recheck current authority without side effects on both paths. Effects use the same session, never commit or call external services. A successful commit publishes only a resource UUID to the caller. Cancellation, lock timeout or failed commit must release the lock and roll back all changes. No new dependencies.

## S06 durable work

The source service enqueues typed events and one delivery job per mandatory consumer in its transaction. Scheduled work supplies a stable UUID bucket, event identity and due instant. The scheduler repeatedly promotes up to 100 overdue rows under a transaction advisory lock for the current minute. Uncommitted work remains invisible. Multiple local worker processes can run independently. Each claims one row using SKIP LOCKED. A 30-second lease carries a fresh fencing token. During external delivery the worker renews every eight seconds with separate transactions. Delivery has a 90-second budget and the database effect has ten seconds.

Only the current unexpired holder may finalize. Its guarded database effect, receipt and completion share a transaction. External delivery is at least once. Providers must deduplicate by handler and event UUID and handlers must recheck live rights. Cancellation leaves unfinished work recoverable by lease expiry. SIGTERM requests drain after the current item. Failure delays have jitter from 1 to 300 seconds, with a maximum of eight attempts before dead letter. No broker or new packages.

From backend in an isolated local worker environment with APP_ENV=local and DB_WORKER_PASSWORD, run `uv run --locked python -m app.jobs scheduler` and separately `uv run --locked python -m app.jobs worker`. Only local and test modes are enabled. No domain schedule or external provider is installed.

## S07 admission

The public lifespan owns a lazy redis-py 8.2.0 asyncio client and the existing API database pool. Each replica shares the same Redis primary and dedicated HMAC key. Redis has at most 16 connections per process, a 400 ms connect timeout, 500 ms socket timeout and a one-second outer deadline. No automatic retries. Close the client on shutdown. Redis availability stays outside mandatory readiness so withdrawal can proceed through PostgreSQL.

Boundary checks host and route before admission and body parsing. PUBLIC maps each server-approved method and path to an Action or Withdrawal. It is empty outside tests. The service in `app/core/limits/service.py` builds domain-separated keys. The adapter in `app/adapters/redis/windows.py` uses one EVAL on a common hash slot. A window starts on its first admitted request. Check every counter before incrementing any. Denials leave TTLs intact. The longest exhausted TTL determines the delay. Replica clocks and restarts do not control expiry. An uncertain reply may cost one attempt. Never repeat the write automatically. Loss of Redis data resets transient counters.

Safety requests always use their own transaction in the existing bounded API pool. The service sets a 750 ms lock timeout and a 1.5 second total budget. It never waits for Redis. The owning service must reauthorize and perform its mutation separately with S05 replay protection and S06 after-commit delivery. Pool exhaustion or PostgreSQL failure can still return 503. The scheduler runs bounded expiry cleanup in a fresh worker transaction after promotion. No additional database pool, broker or product handler.

## S08 Android foundation - PASS (owner-run Windows verification)

Under `android/app/src/main/kotlin/dev/risecircle/shell/core/`, network/Wire.kt models the server fixtures. network/Transport.kt separates ordinary resource calls from transfers. storage/PrivateStore.kt owns the queue, Android Keystore and a display preference. sync/Queue.kt owns scheduling, atomic claims and asynchronous state. The app provides HiltWorkerFactory through Configuration.Provider. WorkManager initializes on demand. StorageEntry.kt is debug-only.

The existing catalog adds Retrofit and its Kotlin Serialization converter 3.0.0, OkHttp and MockWebServer 5.3.2, JSON 1.9.0, Room runtime and compiler 2.8.4, DataStore Preferences 1.2.1, WorkManager 2.11.1 and AndroidX Hilt Work and compiler 1.3.0. Existing KSP 2.3.6 remains. App configuration locking, seeded SHA-256 metadata and a strict clean verification path are in place. The owner verified the debug graph and Room export.

A future authenticated caller supplies a generation, AuthorizedSource and origin-bound ResourceRepository. The generation is a random local session namespace, never permission. WorkManager receives only namespace and operation UUIDs. The source resolves an encrypted reference to a command in memory. No source is registered in the diagnostic shell. StateFlow exposes outcomes without UI content. The existing lifecycle-aware Compose diagnostics remain unchanged.

## S09 checkpoint foundation - PASS (owner-run Windows verification)

`backend/pyproject.toml` and `backend/uv.lock` add test-only `schemathesis==4.35.3` (MIT; 63 locked packages across Windows AMD64 and Linux x86_64) without new Android dependencies. `quality/e2e/foundation/` hosts the isolated test-only authenticated ASGI fixture (`fixture_app.py`), OpenSSL loopback TLS generator (`tls.py`), spawned worker entrypoint (`worker_proc.py`), disposable PostgreSQL/Redis/dual-ASGI/drop-proxy orchestrator (`stack.py`), emulator session bridge (`emulator_session.py`), and `test_foundation.py`.

`android/app/.../core/network/Transport.kt` adds internal `TestTransportTrust` and `authHeader` parameters to `ResourceRepository`, strictly guarded to `allowTestLoopback = true` and loopback HTTPS (`127.0.0.1`/`localhost`); insecure production URLs or non-loopback custom trust throw `IllegalArgumentException`. `FoundationTest.kt` exercises real TLS + WorkManager + Room + Keystore against the host foundation stack over `adb reverse`. `.github/workflows/checks.yml` retains `workflow_dispatch` (`PO-05`) and adds Docker/OpenSSL runtime preflight.
