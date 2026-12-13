# FILE 02 - STEP DIGESTS (S01-S77 and O1-O5)

REFERENCE ONLY. DO NOT EXECUTE ANY STEP IN THIS FILE.

These are condensed descriptions of what each roadmap step is supposed to deliver. They were derived from the PRD's copy-paste coding prompts. The original prompts began with "Execute only S##" - that wording was removed on purpose. In THIS session you are auditing documentation, not building.

How to use this file:
1. For each step, compare "SCOPE / PATHS", "DATABASE" and "API" with what actually exists in the repository (read-only).
2. Use "needs" to detect out-of-order work (something built before its required inputs).
3. Use "decisions/gates" to detect work that depends on an OPEN (unapproved) rule.
4. Anything in the repository that no step here describes is a candidate for "NOT REQUIRED / SCOPE DRIFT".

Removed from every step because it was identical boilerplate: "inspect the working tree first", "never rely on chat history", "preserve the stack", "pin new dependencies", "derive actor from verified session", "protect writes with idempotency keys", "run all checks via scripts/verify", "report PASS/FAIL/BLOCKED", "do not start the next step". Those rules still apply (see FILE 00 and FILE 01 Part 2).

Standing facts that apply to EVERY step:
- Strict linear order S01 -> S77. Checkpoints (S09, S14, S21, S26, S31, S43, S55, S61, S66, S70, S76) verify everything before them.
- O1-O5 are optional and NOT selected. Anything built for them without written owner selection is scope drift.
- Real peer monitoring (last-activity, usage sharing to a friend) and real cross-app blocking may only be connected at S73 / S75 after gates S72 / S74 (P1 / P2). Before that, use synthetic fixtures and fakes in isolated tests only.
- D01-D22 and C1-C5 are OPEN until the owner approves exact wording (stored in docs/decisions/).


---

## PHASE: Foundation and trust boundaries

### S01 - Establish a reproducible repository
kind: REQUIRED
needs (direct inputs): none
feeds (used by): S02, S03
decisions/gates: none
SCOPE / PATHS: root build files, scripts/verify, quality/fixtures, .github/workflows/checks.yml, backend/pyproject.toml, eight root documents. (+ their tests, registrations, verification scripts, records.) New dependencies — Git, uv, supported Python 3.12 patch, pytest, Ruff, mypy. No live deployment.
BUILD: Inspect even an empty directory. Establish the listed layout, verification runner and CI with a real configuration smoke test. Record the fixed stack, security boundaries, selected step order policy and conditional release blocks. Never replace an existing project.
Create these eight root files in this step, with planned versus verified entries clearly separated. Record this charter before any feature:
• PROJECT_CONTEXT.md — Social accountability for friends, couples and groups. Core journeys are consent, four-stage support, private screen-time recovery, real-life goals, reviewed and log challenges, weekly ranking, rotating partners, shared rituals and group chat. Confirmed owner choices: all original core capabilities mandatory including peer last activity, monitoring and temporary app control. Launch blocked until distribution review P1 and device capability P2. P3 covers operator credentials, deployments, budgets and operator approvals. Appeals use only written statements, decision history and timestamps, never retained proof. Review timeout 12 h after valid submission yields an unreviewed pass. Section cleanup is a separate 12 h operation. Competition gives 10 per verified win, 5 per unreviewed, three counted wins per day and up to 30 for lower use. Unknown usage is never a measured zero. No money features. O1 thanks, O2 voice, O3 comeback, O4 recap and O5 real-life plans are individually unselected. No unapproved product rule. Record the roadmap ranges: 01–09 foundation, 10–21 identities and circles, 22–31 communications and growth, 32–43 consent and wellbeing, 44–55 challenges, 56–62 competition and rituals, O1–O5 elective, 63–71 privacy and operations, 72–77 platform and release. Require explicit stored decisions before a step using D01–D22 or C1–C5. Future steps supply exact wording.
• ARCHITECTURE.md — Single Android Gradle app under android/app/src/main/kotlin/<namespace>/{core,feature} with Hilt, typed Navigation Compose, ViewModel → repository → Retrofit/OkHttp + Kotlin Serialization, Room local projections, DataStore preferences, Keystore secrets, WorkManager. Use package isolation and injected clocks. Python modular monolith under backend/app/{core,domains,adapters,jobs,admin} with FastAPI ASGI router → Pydantic v2 schema → service/transaction → repository. SQLAlchemy 2 async, psycopg 3, PostgreSQL 17, Alembic only. Durable job and outbox workers, Upstash Redis admission and hint fanout, native WebSocket + REST repair, FCM, SES, private S3, workforce OIDC, Docker Compose, GitHub Actions, Terraform, ECS/RDS, CloudWatch/OpenTelemetry and redacted Sentry. No provisioning. Use contracts/, quality/, scripts/, ops/, docs/decisions/ and backend/tests/. PascalCase Kotlin types, lowerCamelCase members, Python/SQL/wire snake_case. Pin versions only at first use.
• DATABASE_SCHEMA.md — Plan principal → sessions, memberships → grants and scopes → actions, goals → dated instances → logs, attempts → media or log evidence → result revisions → scored days → weekly rosters. All UTC, local IANA date attribution. Service owns transactions, separate runtime roles with forced RLS and server-set transaction actor. UUID PK, real FKs, checks, indexed scoped uniqueness, migrations with one parent and explicit rollback. Separate planned from installed.
• API_CONTRACTS.md — /v1 REST, strict request DTOs, additive outputs, UUID id and version, UTC RFC3339, stable error envelope, paginated {items,next_cursor,server_time}, idempotency keys, no unsafe retries, contracts/openapi.json and cross-language fixtures. Emit committed hints only. No trust in Android.
• SECURITY_REQUIREMENTS.md — Deny by default. Check live session, ownership or delegated scope, membership, object relation and current consent per action and sensitive delivery. Never trust user IDs or totals. Argon2id, short JWT, rotated refresh, HTTPS, private admin, anti-abuse, hard-delete proof, centralized soft-delete filters and a threat register. Preserve revocation first. P1 needs written clearance for actual adult peer monitoring. P2 needs supported reversible enforcement on actual devices. Neither is currently satisfied. Request early owner feasibility review and record the unresolved release risk now. Never wait until the final audit to disclose it.
• TESTING_STRATEGY.md — Establish a verification matrix for every module, local and CI commands as installed, real PostgreSQL/Redis, JVM, Android emulator, physical devices, integration, policy, security, compatibility and restore tests. Missing required evidence blocks progress.
• IMPLEMENTATION_STATUS.md — For each step record ID, revision, prerequisites, exact approvals, work completed, test commands with results and evidence paths, unresolved issues, rollback and next eligible step. Mark only verified work PASS. Track conditional deferrals separately.
• CHANGELOG.md — Record narrow changes, compatibility and rollback notes. Keep docs accurate after every step. Do not create stubs for future services.
ANDROID: Reserve android/ for Gradle. Do not generate feature code.
BACKEND: Build typed environment parsing with local/test/stage/prod separation. Reject a missing or invalid environment and secret defaults in production.
DATABASE: No schema. Record PostgreSQL and Alembic as exclusive owners.
API: No public endpoints. Define scripts/verify as the stable local and CI entry point. It must fail on a missing required suite.
SECURITY: Ignore secrets, signing material and generated artifacts. Pin dependencies and CI actions. Deny secret-bearing logs and fork credentials. Preserve least privilege, redaction and the server authority boundary. Never treat an Android value as authorization.
EDGE CASES: An existing incompatible stack requires an inventory and approval. Preserve unrelated working changes.
TESTS EXPECTED: Run locked install, lint, type checks and positive and negative environment tests twice from clean state. Deliberately fail the smoke test and restore it.
DONE WHEN: Clean checkout reproduces smoke evidence. CI invokes the same runner. All eight documents exist with truthful initial status.

### S02 - Build the Android shell and lifecycle test harness
kind: REQUIRED
needs (direct inputs): S01
feeds (used by): S08, S09, S35, S69
decisions/gates: none
SCOPE / PATHS: android/ settings and wrapper, app/build.gradle.kts, app manifest, android/app/src/main/kotlin/<namespace>/core/ui, android/app/src/main/kotlin/<namespace>/core/navigation, android/app/src/main/kotlin/<namespace>/core/concurrency, android/app/src/main/kotlin/<namespace>/MainActivity. (+ their tests, registrations, verification scripts, records.) New dependencies — stable SDK 37, min 29, compatible JDK/Gradle/AGP, Kotlin, Compose BOM, Material 3, Navigation Compose, Hilt/KSP, Lifecycle, JUnit, Turbine, coroutines-test, debug LeakCanary. No live deployment.
BUILD: Create a buildable single-activity shell and injectable clock/dispatcher interfaces. Use a development diagnostic surface only until auth exists. Pin versions in the catalog.
Record the planned screen graph. Signed-out → identity → Today after validation. Signed-in destinations Today, Circles, Challenges, Rankings and Profile. Nest support, chat and rituals under circles, private wellbeing and recovery under Today, evidence and appeals under attempts. Inbox is a protected destination. Add only real destinations when their features exist. Use Main for UI, injected IO for blocking work and Default for computation. Track process restoration separately from rotation. SharedFlow for expendable effects only.
ANDROID: Implement a typed navigation root, lifecycle-collected immutable StateFlow, sealed screen states, hoisted actions, scoped ViewModel and accessible loading/error UI. Test remember vs rememberSaveable, SavedStateHandle, keyed effects and cleanup.
BACKEND: No service change.
DATABASE: No persistent model.
API: Define AppGraph, AppDispatchers and Clock interfaces. No invented server state.
SECURITY: Use a reversible development namespace if no owner ID. Keep release signing disabled, debug-only networking segregated, exported activity minimal. Preserve least privilege, redaction and the server authority boundary. Never treat an Android value as authorization.
EDGE CASES: Rotation, large fonts, edge insets, repeated composition, process kill and state restoration.
TESTS EXPECTED: Run Gradle lint, assembleDebug, testDebugUnitTest and instrumented recreation, back-stack and accessibility checks on emulator. Check leak and main-thread diagnostics.
DONE WHEN: Shell launches after recreation, retains a benign draft and starts exactly one effect per key. CI can repeat the build.

### S03 - Define the FastAPI boundary and wire format
kind: REQUIRED
needs (direct inputs): S01
feeds (used by): S04, S05, S07, S08, S09, S68
decisions/gates: none
SCOPE / PATHS: backend/app/main.py, backend/app/core/config, backend/app/core/http, contracts/, backend/tests/contracts. (+ their tests, registrations, verification scripts, records.) New dependencies — FastAPI, Uvicorn, Pydantic v2, pydantic-settings, HTTPX, pytest-asyncio. No live deployment.
BUILD: Create ASGI application factory, lifespan and versioned router. Establish central errors, request IDs, structured logs, bounded content size, trusted hosts and explicit public-route allowlist.
Standardize {error:{code,message,request_id,fields:[]}}. UUID IDs, integer versions, UTC RFC3339 times, ISO dates, explicit units and nullability. Lists {items,next_cursor,server_time}, limit 20 default/50 max, stable (time,id) or sequence, opaque signed cursors bound to actor, filters and expiry. 200 read/update, 201 created, 202 async, 204 empty. Strict request schemas, bounded lengths, typed response allowlists. No breaking /v1 changes. Keep internal and test-only routes out of public docs.
ANDROID: No Android changes. Emit real JSON fixtures for its later decoder.
BACKEND: Add internal liveness and readiness registry. Fail closed for every non-allowlisted route until identity is wired. Redact validation errors and handle task failures cleanly.
DATABASE: No domain data. Readiness must name only installed dependencies internally.
API: GET /internal/live and /internal/ready → {status}. /v1 is the domain prefix. Export normalized OpenAPI plus error examples for 400/401/403/404/409/410/413/415/422/429/503.
SECURITY: Disable public docs, debug dumps and permissive CORS in release. Log request_id, pseudonymous user_id and circle_id or null, route template, latency and status. Preserve least privilege, redaction and the server authority boundary. Never treat an Android value as authorization.
EDGE CASES: Malformed JSON, unknown keys, invalid numbers, unhandled exception, hostile request ID, startup and shutdown failure.
TESTS EXPECTED: Use HTTPX lifespan tests, malformed fixture suite, log capture, auth-allowlist negative test and reproducible OpenAPI diff.
DONE WHEN: Health works without credentials only on internal ingress. Unexpected exceptions return sanitized errors and never reveal test secrets.

### S04 - Install PostgreSQL and a safe migration pipeline
kind: REQUIRED
needs (direct inputs): S03
feeds (used by): S05, S06, S09, S67, S71
decisions/gates: none
SCOPE / PATHS: ops/compose/, backend/app/core/db, backend/alembic.ini, backend/migrations/, backend/tests/integration/db. (+ their tests, registrations, verification scripts, records.) New dependencies — PostgreSQL 17, SQLAlchemy 2 async, psycopg 3, Alembic, Docker Compose, Testcontainers. No live deployment.
BUILD: Provision isolated local and ephemeral-test databases, naming convention, baseline migration and schema verification. Do not put migration privileges in API processes.
Document lock order by sorted principal IDs, circle, memberships, grant, aggregate, attempt, asset, balance, outbox. READ COMMITTED with locked recheck or expected version, bounded whole-transaction retries on 40001/40P01 for idempotent commands only. No external I/O under locks. Plan expand → compatible deploy → resumable backfill → verification → separately approved contraction. Never downgrade live data to recover a binary.
ANDROID: No local database dependency.
BACKEND: Yield one AsyncSession per request or task. Explicit transaction scope with rollback on exception or cancellation. Add timed DB readiness and pool metrics.
DATABASE: Separate owner, migrator, api, worker and restricted admin roles. No runtime BYPASSRLS. Pool 5+0 per process, acquisition 3 s, ≥25% reserve. Baseline owns migration metadata or a useful infrastructure schema only. Test real runtime roles.
API: Database readiness returns 503 on outage. Preserve health shape. Define unit-of-work and repository boundaries.
SECURITY: Bind SQL parameters. Validate environment and host before migration. Require TLS outside isolated local/test. No automatic create_all. Preserve least privilege, redaction and the server authority boundary. Never treat an Android value as authorization.
EDGE CASES: Broken connection, cancelled task, unavailable host, parallel migration runner, exhausted pool.
TESTS EXPECTED: Run blank upgrade, single head, downgrade in disposable DB, re-upgrade, alembic check and readiness fault injection. Attempt DDL as api. Test connection return.
DONE WHEN: One reviewed revision chain. Runtime DDL fails. Sessions release on failure. A second migrator cannot race the first.

### S05 - Enforce actor isolation, audit and mutation identity
kind: REQUIRED
needs (direct inputs): S03, S04
feeds (used by): S06, S07, S08, S09, S10, S11, S16, S18, S27, S36, S46
decisions/gates: none
SCOPE / PATHS: backend/app/core/security, backend/app/core/idempotency, backend/app/core/audit, backend/migrations/versions, backend/tests/security. (+ their tests, registrations, verification scripts, records.) New dependencies — standard crypto primitives only. No live deployment.
BUILD: Define server-only Actor and scoped unit of work. Add policy helpers and reusable denial tests. No public identity yet. Set transaction-local principal and operation from verified context only.
Apply ENABLE and FORCE ROW LEVEL SECURITY, default-deny USING and WITH CHECK on sensitive tables. Bind actor using transaction-local set_config after authentication. No broad definer functions. If needed, restrict role, fixed search_path, fully qualified names, revoke PUBLIC execution and test against recursive RLS. Append these controls to permanent review and schema checks.
ANDROID: Preserve wire fixtures.
BACKEND: Create authorization dependency, request digest and mutation guard. Reauthorize before replay. Stage minimal append-only audit entries with outcomes. Reject missing actor for scoped work.
DATABASE: Add audit_events and mutation_keys unique(actor_id,operation,scope,key), digest, resource reference, expiry ≥72 h. Use opaque security-subject UUIDs, no client FK. FORCE RLS, scoped read/write, immutable audits and purge role. Test real runtime roles.
API: Idempotency-Key UUID, same payload → existing authorized reference, mismatch → 409. Never retain secret responses. Missing identity → 401, hidden object → 404.
SECURITY: Fail closed on missing settings. No user-provided SQL context, dynamic identifiers or body logs. A privileged audit reader cannot change data. Preserve least privilege, redaction and the server authority boundary. Never treat an Android value as authorization.
EDGE CASES: Two transactions reuse a connection, simultaneous duplicate, failed commit, consent later revoked and a changed replay.
TESTS EXPECTED: Test direct SQL as each real role and absent context, concurrent requests, rollback, unrelated actor reuse, catalog RLS drift and secret redaction.
DONE WHEN: Only one effect commits. Missing actor or another pooled user sees zero private rows. Replayed response rechecks current rights.

### S06 - Make scheduled work and events durable
kind: REQUIRED
needs (direct inputs): S04, S05
feeds (used by): S07, S09, S10, S15, S17, S19, S22, S24, S28, S30, S34, S40, S47, S49, S51, S56, S63, S67, S68, S71
decisions/gates: none
SCOPE / PATHS: backend/app/jobs/, backend/app/core/outbox, ops/compose/, backend/migrations/versions, quality/fixtures/jobs. (+ their tests, registrations, verification scripts, records.) New dependencies — PostgreSQL durable queue and scheduler, no task broker. No live deployment.
BUILD: Define event, job, lifecycle and projection handler registries. Build one scheduler and independently restartable workers. A missing mandatory handler remains a visible unresolved obligation.
Make CI require every domain to declare deletion, retention, authorization, moderation where relevant and job ownership in a registry. Consumers not installed yet remain named pending obligations, never success. Keep staging and production feature gates closed until all required handlers work.
ANDROID: No push or sockets yet.
BACKEND: Commit outbox rows in source transactions. Claim via SKIP LOCKED and lease token. Execute external I/O outside locks, finalize only matching token. Retry jitter 1 s–5 min up to 8, dead-letter and audit redrive. Drain on SIGTERM.
DATABASE: jobs unique(kind,scope,due_key), outbox_events unique(event_id), handler_receipts unique(handler,event_id). Index due state, expiry and pending events. Advisory transaction lock per scheduling bucket, one-time enqueue, lease heartbeat and fencing. Test real runtime roles.
API: Internal enqueue, claim, finish, redrive, revoke hooks and event schema {event_id,stream,seq,kind,resource_id,version,occurred_at}. No unauthenticated management API.
SECURITY: Narrow worker procedures and role. Payloads contain identifiers, never proof, credentials or raw observations. Preserve least privilege, redaction and the server authority boundary. Never treat an Android value as authorization.
EDGE CASES: Crash before or after external call, stale worker after lease expiry, poison record, missed schedule and two schedulers.
TESTS EXPECTED: Use two workers, rollback producer, kill one between delivery and acknowledgment, recover overdue buckets and assert stale completion fails.
DONE WHEN: No uncommitted event becomes visible. Duplicate dispatch cannot double a guarded database effect. Retry, dead letter and replay are observable.

### S07 - Distribute rate limits and protect safety operations
kind: REQUIRED
needs (direct inputs): S03, S05, S06
feeds (used by): S08, S09, S10, S11, S18, S24, S37, S46, S67
decisions/gates: none
SCOPE / PATHS: backend/app/core/limits, backend/app/adapters/redis, ops/compose/, backend/tests/integration/limits. (+ their tests, registrations, verification scripts, records.) New dependencies — redis-py asyncio, local Redis, Upstash TLS configuration. No live deployment.
BUILD: Create shared atomic window or token-bucket checks by operation, actor or target and trusted ingress IP. Preserve database quotas for daily business effects.
ANDROID: No client changes yet.
BACKEND: Use atomic Redis script and bounded pool. Baseline 120/min per actor and 60/min/IP anonymous. Install operation-specific keys as routes arrive. Reject expensive writes with 503 on outage. Preserve revocation, exit and deletion via separate bounded DB path.
DATABASE: Add short-lived safety_limit_buckets with atomic guarded upsert and expiry cleanup or reuse a verified equivalent. No long-lived raw network addresses.
API: 429 + Retry-After integer seconds and standard error. 503 distinct from quota denial. Internal limit(action,dimensions).
SECURITY: Use keyed hashes for identifiers. Trust forwarded headers only from configured proxies. No local-only fallback. Preserve least privilege, redaction and the server authority boundary. Never treat an Android value as authorization.
EDGE CASES: Two API replicas, clock boundary, TTL reset, spoofed address and Redis failure.
TESTS EXPECTED: Run parallel requests across two app instances, exceed a limit, restart an instance and interrupt Redis. Test safety route fallback with actor checks.
DONE WHEN: Combined limit holds and accurate retry delay survives replica changes. Critical withdrawal path remains available.

### S08 - Connect Android transport and private storage
kind: REQUIRED
needs (direct inputs): S02, S03, S05, S07
feeds (used by): S09, S13, S23, S29, S35, S50
decisions/gates: none
SCOPE / PATHS: android/app/src/main/kotlin/<namespace>/core/network, android/app/src/main/kotlin/<namespace>/core/storage, android/app/src/main/kotlin/<namespace>/core/sync, android/app build settings, contracts/examples. (+ their tests, registrations, verification scripts, records.) New dependencies — Retrofit, OkHttp, Kotlin Serialization, Room/KSP, DataStore, WorkManager with Hilt, MockWebServer. No live deployment.
BUILD: Build typed repositories, account-generation namespace and retry policy. Add contract fixtures as JVM tests. No login or business UI yet.
ID-bearing mutation key before send, Optimistic UI only for reversible logs and messages with rollback. Retry safe reads or explicitly protected commands on transport, 408/429/502–504 with full jitter 0.5–8 s, honoring Retry-After. Never auto-retry credentials, streams, signed URLs or an unprotected write. Transfer client timeout 90 s, host allowlist and no cross-host auth.
ANDROID: Use suspend APIs and injected IO. Store minimal encrypted pending intent metadata in Room, non-sensitive preferences in DataStore. Add unique work by account and operation. Cancel old generation on switch. No main-thread I/O.
BACKEND: Keep OpenAPI and errors unchanged. Implement no new server route.
DATABASE: Export Room schemas and migration tests. Unique local operation ID with states pending/sending/unknown/confirmed/failed. No destructive fallback.
API: Parse UTC, local dates, nullable fields and opaque cursors. Unknown enum → unavailable. Timeouts 5/15/25 s connect/read/total. Safe reads or expressly idempotent requests only, three attempts max with jitter, Retry-After, no blind 401 replay.
SECURITY: TLS only outside isolated debug. Disable body logging, cleartext, implicit write retries and unsafe redirects. Keystore AES-GCM with new IV per write, no backup of sensitive state. Preserve least privilege, redaction and the server authority boundary. Never treat an Android value as authorization.
EDGE CASES: Offline, cancellation, unknown response after send, duplicate work, key loss, process restart, 401 loop and malformed payload.
TESTS EXPECTED: MockWebServer delay and dropped response, golden serialization round trip, Room reopen, unique-worker race and rotation. Verify no sensitive state in saved bundle.
DONE WHEN: Cancelled call stops, unsafe writes send once and pending intent survives process death only within its account.

### S09 - Checkpoint · device, API, database and workers
kind: REQUIRED - CHECKPOINT
needs (direct inputs): S02, S03, S04, S05, S06, S07, S08
feeds (used by): S10, S69
decisions/gates: none
SCOPE / PATHS: quality/e2e/foundation, scripts/verify, .github/workflows/checks.yml. (+ their tests, registrations, verification scripts, records.) New dependencies — Schemathesis for isolated schema checks. No live deployment.
BUILD: Prove the real emulator → ASGI → PostgreSQL path using a test-only authenticated fixture. Prove a committed event reaches a test worker and rollback does not.
ANDROID: Run actual network stack on emulator with isolated test trust. Reject insecure production configuration.
BACKEND: No shipping diagnostic route. Verify fixture is absent outside tests and fail CI on unclassified endpoints or incompatible schema changes.
DATABASE: Apply real migrations, test null actor, RLS and pool reuse. Race two schedulers inside isolated CI.
API: Golden error and success JSON must decode on Android. Compare normalized OpenAPI and events with tracked versions.
SECURITY: Assert no fixture credentials, debug endpoints or stack traces in release output. Preserve least privilege, redaction and the server authority boundary. Never treat an Android value as authorization.
EDGE CASES: Drop response after commit, suspend process, restart worker and disconnect Redis.
TESTS EXPECTED: Run full foundation suite, contract fuzz against fixtures, clean install, emulator instrumentation, old supported fixture and migration matrix.
DONE WHEN: One logical effect, one downstream receipt and no tenant crossover. All runtime dependencies have repeatable local checks.


---

## PHASE: Identity, safety and circles

### S10 - Register and verify an email identity
kind: REQUIRED
needs (direct inputs): S05, S06, S07, S09
feeds (used by): S11, S12, S13, S14
decisions/gates: D01, D21 (OPEN until owner approves exact wording)
SCOPE / PATHS: backend/app/domains/identity, backend/app/adapters/mail, backend/app/jobs/email, ops/compose/, backend/migrations/versions/. (+ their tests, registrations, verification scripts, records.) New dependencies — argon2-cffi, email-validator, boto3 SES port, Mailpit. No live deployment.
BUILD: Create a pending account, verify email through a one-use challenge and activate only after eligibility and terms. Limit secrets to the identity boundary.
Use synthetic accounts only before the complete policy and operational gates. Ensure later terms, profile, time and erasure handlers cannot be bypassed through a pending identity. Resolve the owner-approved real app identifier separately before a signed release.
ANDROID: No client screen yet.
BACKEND: Normalize email trim/lower before uniqueness. Password 15–128 unchanged, Argon2id 64 MiB/t3/p1 in bounded pool. Six-digit purpose-bound keyed OTP digest, 10 min, 5 attempts, resend cooldown 60 s. Mail worker generates a fresh code before sending, no plaintext in jobs.
DATABASE: principals, users, terms_acceptances, otp_challenges. Unique normalized email and live purpose generation. Enforce pending/active/deleting/tombstone, narrow pre-auth functions. Test real runtime roles.
API: POST /auth/register(email,password,display_name,zone,terms_version,adult_confirmed) → 202 generic. POST /auth/otp/send(email,purpose) → 202. POST /auth/verify(email,code) → 204.
SECURITY: 3 sends/address/h and 10/IP/h. Verify 5 per challenge and 20/IP/15 min. Monitor enumeration and timing. No code or recipient in telemetry.
EDGE CASES: Simultaneous registration, bounced email, expired code and older generation arriving late.
TESTS EXPECTED: Test two normalized addresses, double verification, lockout, expired/resend, queue retry and Mailpit delivery.
DONE WHEN: One active account and one consumed code. Pending account has no protected access.

### S11 - Issue, rotate and revoke sessions
kind: REQUIRED
needs (direct inputs): S05, S07, S10
feeds (used by): S12, S13, S14, S15, S16, S17, S23, S24, S64
decisions/gates: none
SCOPE / PATHS: backend/app/domains/sessions, backend/app/core/security, backend/migrations/versions/. (+ their tests, registrations, verification scripts, records.) New dependencies — PyJWT with cryptography, asymmetric RS256. No live deployment.
BUILD: Wire the verified principal into protected REST and a reusable live-session verifier. Bind per-device families and revoke on reuse.
On logout remove remote device bindings and notify active channels through registered handlers. For offline logout invalidate the UI and clear local credentials immediately. Never imply offline logout revoked the server. Provide an authenticated remote invalidation path when the user regains access.
ANDROID: Preserve anonymous transport interface.
BACKEND: Authenticate active users, throttle 5 failures/account and 30 attempts/IP per 15 min. Validate fixed algorithm, trusted kid, iss, aud, typ, sub, sid, jti, iat, nbf, exp, ≤30 s skew. Access 10 min. Rotate 256-bit opaque refresh with absolute 30 d family.
DATABASE: sessions, refresh_tokens unique digest and one live successor per family. Lock token and family. Commit family revocation before returning reuse error. Publish session-invalidated outbox. Test real runtime roles.
API: POST /auth/login(email,password) and /auth/refresh(refresh_token) → {access_token,refresh_token,expires_in,session_id}. POST /auth/logout and /auth/logout-all → 204. GET /me → own safe profile.
SECURITY: Check live session on every action. No JWT-sourced admin role, secret replay, query tokens or cached permission.
EDGE CASES: Concurrent refresh, stolen old token, unknown kid, terminated account and lost rotation response.
TESTS EXPECTED: Run adversarial claims fixtures, parallel refresh and stale-access check, key overlap and cross-account session tests.
DONE WHEN: Exactly one rotation can win. Reuse invalidates the family including its successor. Old access fails on next request.

### S12 - Recover passwords without exposing accounts
kind: REQUIRED
needs (direct inputs): S10, S11
feeds (used by): S13, S14
decisions/gates: none
SCOPE / PATHS: backend/app/domains/identity/recovery, backend/app/domains/sessions, backend/app/jobs/email, backend/migrations/versions/. (+ their tests, registrations, verification scripts, records.) New dependencies — none. No live deployment.
BUILD: Use separate reset purpose and short single-use grant. Reset credentials and revoke all sessions together.
ANDROID: Keep generic responses compatible.
BACKEND: Send via established mail adapter. Verify code atomically. Consume grant and change password under principal lock. Apply identical throttles to missing accounts.
DATABASE: reset_grants keyed digest, subject, expires_at ≤5 min, consumed_at. Increment credential version and enqueue revocation in transaction. Test real runtime roles.
API: POST /auth/password/request(email) → 202. POST /auth/password/verify(email,code) → reset_grant. POST /auth/password/confirm(grant,new_password) → 204.
SECURITY: No reset token in links, logs or replay table. Reuse password validation, OTP limits and address/IP throttles.
EDGE CASES: Deleted account between steps, old registration OTP, two simultaneous confirmations and response loss.
TESTS EXPECTED: Check generic account responses, wrong purpose, five failures, duplicate confirm and all prior devices after reset.
DONE WHEN: One password change. No existing access or refresh credential remains valid.

### S13 - Complete Android sign-in and recovery
kind: REQUIRED
needs (direct inputs): S08, S10, S11, S12
feeds (used by): S14, S20, S29, S33, S65
decisions/gates: none
SCOPE / PATHS: android/app/src/main/kotlin/<namespace>/feature/auth, android/app/src/main/kotlin/<namespace>/core/session, android/app/src/main/kotlin/<namespace>/core/navigation, android/app/src/main/kotlin/<namespace>/core/network. (+ their tests, registrations, verification scripts, records.) New dependencies — Android Keystore via existing crypto port. No live deployment.
BUILD: Build registration, verification/resend, login, reset, restore, single-device logout and sign-out-all journeys. Use authenticated navigation only after server validation.
ANDROID: Keystore-encrypt refresh material only. Access token in memory. Single-flight Mutex refresh with token generation check and separate non-recursive client. Clear stack, account data and workers on logout. Explain pending remote logout if offline. Never save secret drafts. No main-thread I/O.
BACKEND: Reuse identity endpoints unchanged.
DATABASE: No server schema. Exclude tokens from Room, backups and SavedStateHandle.
API: Use existing DTOs, one safe replay after 401. Lost refresh response → require sign-in. Never resend old refresh credentials.
SECURITY: No auth headers on external requests. Scrub email/password from traces and prevent protected deep-link bypass.
EDGE CASES: Recomposition during login, cancelled coroutine, process kill during rotation, key invalidation and simultaneous expired calls.
TESTS EXPECTED: Test all screens, ten concurrent 401s, interrupted reset, logout offline, account switch and back navigation.
DONE WHEN: One refresh request per token generation. No old user's content appears after logout or relaunch.

### S14 - Checkpoint · authentication and revocation
kind: REQUIRED - CHECKPOINT
needs (direct inputs): S10, S11, S12, S13
feeds (used by): S15, S16, S21
decisions/gates: none
SCOPE / PATHS: quality/e2e/auth, backend/tests/security/auth, android/app/src/androidTest. (+ their tests, registrations, verification scripts, records.) New dependencies — Maestro in test tooling. No live deployment.
BUILD: Exercise two real emulator sessions with local mail, production-style signatures and real persistence.
ANDROID: Restore after kill and use a protected link after logout. No main-thread I/O.
BACKEND: Trace registration → verification → login → rotation → recovery → logout across requests.
DATABASE: Inspect consumed grants, revocation persistence and isolation after connection reuse.
API: Compare Kotlin and OpenAPI examples for each status, including empty 204 and 429.
SECURITY: Reject invalid issuer, modified payload, stale sid, OTP replay and user_id injection. Search logs for canary credentials.
EDGE CASES: Mail delayed, worker killed, lost rotation response and reset racing ordinary refresh.
TESTS EXPECTED: Run end-to-end with two identities, retry fault injection, security matrix and prior checkpoint.
DONE WHEN: Only fresh credentials work after recovery. No secret captured. Evidence covers simultaneous sessions and service restart.

### S15 - Define civil time, profile and daily boundaries
kind: REQUIRED
needs (direct inputs): S06, S11, S14
feeds (used by): S18, S22, S27, S28, S29, S30, S31, S34, S35, S36, S38, S57, S58, S62
decisions/gates: D03 (OPEN until owner approves exact wording)
SCOPE / PATHS: backend/app/domains/profile, backend/app/core/time, backend/app/jobs/boundaries, android/app/src/main/kotlin/<namespace>/feature/profile, backend/migrations/versions/. (+ their tests, registrations, verification scripts, records.) New dependencies — Python zoneinfo with pinned tzdata, java.time. No live deployment.
BUILD: Implement effective timezone periods and shared server clock. Materialize daily boundaries for future work. Show current and scheduled timezone changes.
Snapshot the prior membership-zone mapping for the current week. Subdivide dates into [start,end) UTC instants, use elapsed time for deadlines. No report may reassign a historical local date from a newly selected timezone.
ANDROID: Load /me, edit display name and zone with confirmation, render server local-day label. Never infer credit from device clock. No main-thread I/O.
BACKEND: Resolve non-existent boundary at first valid instant, repeated boundary once at earlier offset. Catch up missed buckets, keep elapsed deadlines in UTC and prevent double credit across travel.
DATABASE: zone_periods non-overlapping per user, day_boundaries unique(user,local_date) with UTC start/end, zone and processed state. Index next_due_at. Test real runtime roles.
API: PATCH /me(display_name?,zone?) with version → profile, effective_at, server_time, local_date. Reject invalid IANA names.
SECURITY: Actor owns profile. No profile enumeration or authority from device zone.
EDGE CASES: India midnight, 23/25-hour day, leap day, date-line travel, skew and repeated scheduler.
TESTS EXPECTED: Use fake clocks for Kolkata, New York and Pacific/Apia. Test rotation, offline edit conflict and repeated execution.
DONE WHEN: Exactly one business date per credited day. Original dates and elapsed deadlines never change.

### S16 - Isolate workforce administration
kind: REQUIRED
needs (direct inputs): S05, S11, S14
feeds (used by): S17, S21, S53, S67, S70
decisions/gates: none
SCOPE / PATHS: backend/app/admin/, backend/app/core/audit, ops/compose/admin, backend/tests/security/admin. (+ their tests, registrations, verification scripts, records.) New dependencies — Authlib OIDC, Starlette templates, local test IdP. No live deployment.
BUILD: Provide a private minimal case shell and auditable case-authorization port. No business records until case steps.
ANDROID: No consumer admin switch.
BACKEND: Separate admin ASGI entry and audience, server-side OIDC code flow with PKCE, nonce, state, verified MFA assurance, 15 min idle limit and 8 h absolute timeout.
DATABASE: admin_principals, admin_sessions, role_bindings. Separate DB role and append-only case access audits. Scope by assignment.
API: Private /admin/login, /admin/callback, /admin/logout and /admin/cases. Public ingress returns 404. CSRF on mutations.
SECURITY: Trusted proxy allowlist and MFA required even for staging. Secure HttpOnly SameSite cookies, restrictive CSP and escaped output.
EDGE CASES: Session revoked, wrong audience, spoofed proxy and IdP unavailable.
TESTS EXPECTED: Test missing MFA, forged headers, expired cookies, CSRF, unassigned admin and audit integrity with test IdP.
DONE WHEN: Mobile bearer token never opens admin routes. No admin can browse arbitrary account information.

### S17 - Enforce contact safety and moderation
kind: REQUIRED
needs (direct inputs): S06, S11, S16
feeds (used by): S18, S19, S20, S21, S22, S25, S32, S44, S53, S63
decisions/gates: D06 (OPEN until owner approves exact wording)
SCOPE / PATHS: backend/app/domains/safety, backend/app/admin/safety, android/app/src/main/kotlin/<namespace>/feature/safety, backend/migrations/versions/. (+ their tests, registrations, verification scripts, records.) New dependencies — none. No live deployment.
BUILD: Implement report and person-block services, contact policy and minimal assigned moderation queue. Register policies for each future UGC type as it arrives.
Treat potentially sensitive reports as a case reference with bounded reason, no automatic evidence copies. Register terms/report/block coverage for all user-generated content before launch. Document child-safety standards, reporting channels and human escalation without pretending staffing is in place.
ANDROID: Add reusable report/block controls, blocked-person list and terms acceptance. Hide blocked content immediately and retry safety changes first. No main-thread I/O.
BACKEND: Validate target through registered visible-object resolvers. Emit revocation and cleanup in one operation. Enforce terms before publishing. Reviewers can restrict content or access with reason.
DATABASE: user_blocks unique directed active pair, safety_reports, case_assignments and action history. Index both directions. No copy of evidence. Test real runtime roles.
API: POST /reports(kind,target_id,reason), PUT/DELETE /blocks/{principal}, GET /blocks and private /admin/cases/safety routes. Unknown target denied.
SECURITY: Limit reports, prevent self-block, require assigned moderator, no disclosure of reporters. No raw content or arbitrary identifiers in audit.
EDGE CASES: Repeated block, revoked contact during pending delivery, appeal by unrelated admin, unknown target resolver.
TESTS EXPECTED: Use synthetic visible and invisible targets, test queue access, HTML escaping, block both directions, audit and idempotent unblock.
DONE WHEN: Unregistered content fails closed. A blocked relationship cannot authorize future direct interactions.

### S18 - Create circles and pending requests
kind: REQUIRED
needs (direct inputs): S05, S07, S15, S17
feeds (used by): S19, S20, S21
decisions/gates: D02 (OPEN until owner approves exact wording)
SCOPE / PATHS: backend/app/domains/circles, backend/migrations/versions/, contracts/examples/circles. (+ their tests, registrations, verification scripts, records.) New dependencies — none. No live deployment.
BUILD: Create a group and leader membership together. Request entry by name and secret, rotate credentials and handle withdrawal. A pending request confers no circle read.
ANDROID: No Android changes.
BACKEND: Hash invitation secret with Argon2id, normalize name, return generic failure for wrong pair. Throttle joins 5/actor and 20/IP per 15 min. Register circle report resolver.
DATABASE: circles unique normalized name, bound capacity, membership_periods unique live pair, join_requests unique pending pair, invite_generation. Composite same-circle leader FK and deferred invariant. Nonrecursive RLS. Test real runtime roles.
API: POST /circles(name,capacity,password) → 201. GET /circles and /circles/{id}. POST /join-requests(name,password) → pending. GET /me/join-requests. DELETE /join-requests/{id}. POST /circles/{id}/rotate-secret.
SECURITY: No secret in response, log or replay. Minimal leader projection. Active member queries apply block policy.
EDGE CASES: Duplicate name, old credential, concurrent request and rotation, expiring request and withdrawn replay.
TESTS EXPECTED: Race create and join. Verify owner-only updates, pending denial, expiry and cross-circle RLS via real roles.
DONE WHEN: Creator occupies one slot. Only a current request can move to the future decision step.

### S19 - Serialize admission, transfer and exit
kind: REQUIRED
needs (direct inputs): S06, S17, S18
feeds (used by): S20, S21, S22, S24, S25, S32, S34, S44, S49, S59, S62, S64, S65
decisions/gates: none
SCOPE / PATHS: backend/app/domains/circles/membership, backend/app/core/authorization, backend/app/jobs/membership, backend/migrations/versions/. (+ their tests, registrations, verification scripts, records.) New dependencies — none. No live deployment.
BUILD: Decide requests under capacity lock. Add leave, remove, transfer offer and acceptance, disband and authenticated roster. Emit scope invalidation and trigger registered cleanup handlers.
Make the transfer offer explicit to the successor with scoped expiry and cancellation on role loss. Use a database-enforced deferred leader-membership check. Reuse the same exit primitive for deletion and moderation, with a policy for disbanded resources.
ANDROID: Preserve pending state DTOs.
BACKEND: Recheck leader, target, membership generation, expiry, blocks and capacity after locking circle. Commit transfer atomically with exactly one leader. Close transfers on exit. Deny owner exit until transfer or disband.
DATABASE: ownership_offers unique live circle, membership period bounds, active lookup indexes, DB-enforced capacity guard for every insertion. Use narrow procedures and transactionally revoke access. Test real runtime roles.
API: GET /circles/{id}/members and /circles/{id}/requests. POST /join-requests/{id}/decision(accept or reject). POST /circles/{id}/leave, /circles/{id}/remove(member_id), /circles/{id}/transfer(successor_id), /circles/{id}/disband. POST /transfers/{id}/accept. GET /me/transfers.
SECURITY: Only subject can accept transfer. Nonleader cannot decide. Resource policy checks live membership every time.
EDGE CASES: Two approvals for last slot, transfer while removed, removal concurrent with rejoin, repeated disband.
TESTS EXPECTED: Run high-contention approval, direct write denial, ownership and stale-period tests. Check audit and outbox rollback.
DONE WHEN: Capacity never exceeded. Exactly one leader in each live group. Former member loses next access.

### S20 - Complete circle management on Android
kind: REQUIRED
needs (direct inputs): S13, S17, S18, S19
feeds (used by): S21, S33, S45, S60, S65
decisions/gates: none
SCOPE / PATHS: android/app/src/main/kotlin/<namespace>/feature/circles, android/app/src/main/kotlin/<namespace>/core/navigation, android/app/src/main/kotlin/<namespace>/feature/safety. (+ their tests, registrations, verification scripts, records.) New dependencies — none. No live deployment.
BUILD: Expose create, request, pending, moderation, roster, transfer, remove, leave, disband and secret rotation. Integrate safety actions at visible surfaces.
ANDROID: Use typed circle IDs and generation, clear detail stack on exit, transient secret entry, explicit confirmation for irreversible choices. Load pending decisions on resume. No main-thread I/O.
BACKEND: Use existing services only. Add no permission shortcuts.
DATABASE: No new server data. Invalidate scoped local state and pending commands on membership loss.
API: Bind every circle endpoint including transfer inbox, disabled full state and actionable 409 reload.
SECURITY: Never persist invitation secrets or unfiltered rosters. Server decides roles on each operation.
EDGE CASES: Leader changes while screen open, double tap, notification link before auth, kill during acceptance and pending rejoin.
TESTS EXPECTED: Compose tests with role fixtures, emulator join journey and denied deep link. Check talkback and long names.
DONE WHEN: Two users can request and approve, transfer and leave. Stale permissions cannot reveal a member list.

### S21 - Checkpoint · role isolation and capacity
kind: REQUIRED - CHECKPOINT
needs (direct inputs): S14, S16, S17, S18, S19, S20
feeds (used by): S22, S26, S27
decisions/gates: none
SCOPE / PATHS: quality/e2e/circles, backend/tests/security/circles. (+ their tests, registrations, verification scripts, records.) New dependencies — none. No live deployment.
BUILD: Test two circles with overlapping membership, two competing applicants, leader and excluded stranger.
ANDROID: Use Android screens for approval, forced removal, sign-out and rejoin.
BACKEND: Verify every scoped handler and background lookup against a role/attribute matrix.
DATABASE: Run concurrent approvals with multiple app instances, rollback during transfer and direct RLS queries including pooled actor change.
API: Reject path/body ID swaps, old version, wrong leader, old request and extra fields.
SECURITY: Assert no secret, hidden roster or stale membership via caches or replay.
EDGE CASES: Remove a member immediately before a retried response and exercise disband during pending approvals.
TESTS EXPECTED: Repeat last-slot races with randomized ordering and existing authentication regression tests.
DONE WHEN: Zero unauthorized reads or mutations and one remaining slot filled exactly once. No orphan owner.


---

## PHASE: Delivery, communication and personal growth

### S22 - Create an authorized inbox and delivery preferences
kind: REQUIRED
needs (direct inputs): S06, S15, S17, S19, S21
feeds (used by): S23, S24, S25, S26, S32, S34, S37, S44, S51, S54, S59, S62, O1, O5
decisions/gates: D05 (OPEN until owner approves exact wording)
SCOPE / PATHS: backend/app/domains/notifications, backend/app/jobs/notifications, android/app/src/main/kotlin/<namespace>/feature/inbox, backend/migrations/versions/. (+ their tests, registrations, verification scripts, records.) New dependencies — none. No live deployment.
BUILD: Create an in-app inbox driven by committed events. Register membership events first. Future domains add typed audience resolvers and templates.
ANDROID: Build paged inbox, mark-read and category preferences. Revalidate targets before navigation. Retain no sensitive lock-screen preview. No main-thread I/O.
BACKEND: Resolve recipients under current membership and contact policy both at dispatch and read. Use opaque references and suppress expired items.
DATABASE: notification_prefs unique(user,category), inbox_items unique(user,event_id,category) with created, expires and read times. Index unread user/date. Test real runtime roles.
API: GET /inbox, POST /inbox/{id}/read, GET/PUT /me/notification-preferences. Return only permitted destinations.
SECURITY: Owner-only reads. No raw chat, usage, proof, OTP or admin reason in envelope.
EDGE CASES: Duplicate outbox, overnight quiet hours, removed recipient, expired target and deleted subject.
TESTS EXPECTED: Two workers process same message, hidden target on tap, time boundary and UI recreation.
DONE WHEN: One authorized item per event. Preferences persist and another user cannot read it.

### S23 - Deliver and reconcile Android push
kind: REQUIRED
needs (direct inputs): S08, S11, S22
feeds (used by): S26, S41, S68, S70
decisions/gates: none
SCOPE / PATHS: backend/app/domains/devices, backend/app/adapters/fcm, backend/app/jobs/push, android/app/src/main/kotlin/<namespace>/core/push, android/app manifest, backend/migrations/versions/. (+ their tests, registrations, verification scripts, records.) New dependencies — Firebase Messaging via BoM, Google Auth HTTP v1, test push adapter. No live deployment.
BUILD: Bind rotating FCM tokens to active session installations, remove on logout or provider invalidation and reconcile missed state.
ANDROID: Request POST_NOTIFICATIONS only in context on API 33+. Handle denial, channels, token refresh, onDeletedMessages, verified destination, muted categories and WorkManager sync. No persistent foreground service. No main-thread I/O.
BACKEND: Retry transient failures with backoff and TTL. Recheck policy before send. Use generic data hints, no raw payload. No stale redelivery after quiet hours.
DATABASE: device_bindings unique installation and token fingerprint, encrypted token, session FK, binding generation. delivery_attempts unique(event,installation). Test real runtime roles.
API: PUT /me/devices/{installation}(token,platform), DELETE same. Push contains opaque event_id and sync category only.
SECURITY: Service account server-side. Verify installation ownership, clear account data before rebinding. Do not assume a delivered notification.
EDGE CASES: Doze, force-stop, stale token, offline, disabled channel, duplicate push, delayed old-account push.
TESTS EXPECTED: Use provider fake and emulator, simulate token rotation and crash after provider acceptance. Defer verified live delivery explicitly to staging gate.
DONE WHEN: No cross-account notification content. The inbox converges without push and duplicate hints produce one visible update.

### S24 - Authorize live events and REST recovery
kind: REQUIRED
needs (direct inputs): S06, S07, S11, S19, S22
feeds (used by): S25, S26, S32, S62, S68, S70
decisions/gates: none
SCOPE / PATHS: backend/app/core/realtime, backend/app/adapters/redis, android/app/src/main/kotlin/<namespace>/core/realtime, backend/app/domains/sync, backend/migrations/versions/. (+ their tests, registrations, verification scripts, records.) New dependencies — FastAPI WebSocket, existing OkHttp WebSocket and Redis Pub/Sub. No live deployment.
BUILD: Publish minimal committed event hints only. Support recoverable user and circle channels with fresh authorization on every subscription, event and reconnect.
ANDROID: One foreground socket per session. Bearer handshake, 25 s ping, 10 s pong timeout, lifecycle cleanup, jittered reconnect 1–60 s and REST backfill on startup, gap or reconnect. No main-thread I/O.
BACKEND: Close on expired JWT, logout, removed member or invalid grant. Reauthorize before delivery even if invalidation is delayed. Bound subscriptions, frame size and outbound buffer. No session held while idle.
DATABASE: stream_heads and stream_changes unique(stream,seq), transactional per-stream order. Cursor gaps caused by visibility trigger fresh authorized snapshot. Short-lived hints only. Test real runtime roles.
API: WSS /v1/events with subscribe/ack/hint. GET /sync?stream=&cursor= → scoped changes or snapshot_required. Auth close 4401/4403. No tokens in URL.
SECURITY: Allowlisted stream types, current actor, target policy, per-frame validation and no client-originated broadcasts.
EDGE CASES: Lost Redis hint, revoked scope during fanout, duplicated event, missing pong, slow subscriber and cursor expiry.
TESTS EXPECTED: Run two ASGI replicas with real Redis. Race removals, stream gaps, token expiry and rollback. Verify lifecycle and dedupe.
DONE WHEN: No private post-revocation event is sent. REST restores exact visible state after loss.

### S25 - Implement circle chat and reactions
kind: REQUIRED
needs (direct inputs): S17, S19, S22, S24
feeds (used by): S26, S63
decisions/gates: D07 (OPEN until owner approves exact wording)
SCOPE / PATHS: backend/app/domains/chat, android/app/src/main/kotlin/<namespace>/feature/chat, backend/app/jobs/notifications, backend/migrations/versions/. (+ their tests, registrations, verification scripts, records.) New dependencies — none. No live deployment.
BUILD: Use REST for durable commands, socket hints for real-time group messages and reactions. Support sender soft delete, moderation and catch-up.
ANDROID: Keyed LazyColumn, pending bubble by client_uuid, rollback or reconcile, scroll restoration and account-safe queue. No attachment affordance. No main-thread I/O.
BACKEND: Query current join epoch and blocks. Validate message and reaction enums, 30/min per actor each. Sender removal revokes visibility, removes reaction projections and emits tombstone.
DATABASE: messages unique(sender,client_uuid), circle ordered index with deleted_at IS NULL. reactions unique(message,actor) with FK and check. RLS covers blocked and prior-period rows. Test real runtime roles.
API: GET/POST /circles/{id}/messages(text,client_uuid), DELETE /messages/{id}, PUT/DELETE /messages/{id}/reaction(kind). Return message version, safe author, counts.
SECURITY: No arbitrary channel or former-member history. Reports refer to IDs. Hide deleted bodies from sync, notifications and logs.
EDGE CASES: Lost acknowledgment, delayed socket after REST, removed sender, delete racing queued reaction.
TESTS EXPECTED: Race sends and deletes, exercise report and blocked pair, reconnect two devices and restart process with pending text.
DONE WHEN: One message per operation, counts converge, deleted body never reappears in authorized queries.

### S26 - Checkpoint · chat, push and reconnect
kind: REQUIRED - CHECKPOINT
needs (direct inputs): S21, S22, S23, S24, S25
feeds (used by): S31, S43
decisions/gates: none
SCOPE / PATHS: quality/e2e/delivery, backend/tests/integration/realtime, android/app/src/androidTest. (+ their tests, registrations, verification scripts, records.) New dependencies — none. No live deployment.
BUILD: Prove consistent inbox and chat state across disconnected clients, two API replicas and retrying workers.
ANDROID: Test denied notifications, channel mute, process kill, reconnect and account switch. No main-thread I/O.
BACKEND: Interrupt Pub/Sub, duplicate FCM hint, kill dispatcher after send, expire JWT and attempt old subscription.
DATABASE: Inspect committed events only, unique delivery rows, no pooled session leaks per socket.
API: Compare paginated REST snapshot with reconstructed state after gaps, removal and tombstone.
SECURITY: Revoke membership between enqueue and fanout. Verify zero private payloads on old channel.
EDGE CASES: Delayed old-user push, blocked pair, stale outbox and dead connection.
TESTS EXPECTED: Run emulator end-to-end with fake push and real REST/socket. Track live FCM separately for release. Repeat capacity and login tests.
DONE WHEN: Convergence after REST, no duplicate visible item, no dead clients retaining authorization. Provider status reported honestly.

### S27 - Model private goals and dated instances
kind: REQUIRED
needs (direct inputs): S05, S15, S21
feeds (used by): S28, S29, S30, S31
decisions/gates: D04 (OPEN until owner approves exact wording)
SCOPE / PATHS: backend/app/domains/goals, backend/app/jobs/boundaries, backend/migrations/versions/. (+ their tests, registrations, verification scripts, records.) New dependencies — none. No live deployment.
BUILD: Create, revise, soft-delete and list private daily goals. Materialize one effective instance per local day on demand or boundary.
ANDROID: Preserve private route contract for future Today screen.
BACKEND: Resolve effective revision and daily target on server. Make lazy creation and scheduled generation share one guarded operation.
DATABASE: goals owner/live index, goal_revisions unique(goal,effective_date), goal_instances unique(goal,local_date) with target snapshot, units and progress constraints. Composite owner FK and RLS. Test real runtime roles.
API: POST /goals(title,target,unit), GET /goals and /goals/{id}, PATCH and DELETE /goals/{id}, GET /me/today → instances and local_date.
SECURITY: No circle access to personal goals. Soft-delete filters cover instance reads and background enumeration.
EDGE CASES: Two creations same day, deleted goal during scheduling, changed target at midnight and offline date.
TESTS EXPECTED: Race scheduler with GET and verify no duplicate, target revision, hidden deletion and cross-owner access.
DONE WHEN: Every live goal has one visible correct instance for today and history keeps original target.

### S28 - Commit and correct activity logs atomically
kind: REQUIRED
needs (direct inputs): S06, S15, S27
feeds (used by): S29, S30, S31, S44, S52, S56
decisions/gates: none
SCOPE / PATHS: backend/app/domains/activity, backend/app/domains/goals/progress, backend/migrations/versions/. (+ their tests, registrations, verification scripts, records.) New dependencies — none. No live deployment.
BUILD: Write, edit and soft-delete activity amounts. Recalculate instance and emit revision and projection obligations in one transaction. No ordinary log awards.
ANDROID: Preserve stable client_uuid for Android.
BACKEND: Use server logged_at and effective date. Reject future or backdated log dates. Under lock allow edits only before logged_at + 24 h. Serialize affected instance edits and invoke registered credit reconciliation in the same transaction when installed.
DATABASE: activity_logs unique(owner,client_uuid), instance FK and owner match, amount 1–10000, version, logged_at, deleted_at. Partial live indexes owner/time/id and instance. Revision metadata without body copies. Test real runtime roles.
API: POST /goals/{id}/logs(client_uuid,amount,date) → 201 or existing. PATCH /logs/{id}(amount), DELETE same, GET /me/feed?date=&cursor=. Changed duplicate → 409.
SECURITY: Owner-only. Centralize deleted_at IS NULL predicates for every live relation and test joins, jobs and counts. Deletion for privacy remains possible after edit cutoff. No client timestamps or arbitrary score input.
EDGE CASES: Timeout after commit, key reused with new amount, delete versus edit and two edits at boundary.
TESTS EXPECTED: Simulate duplicate requests and rollback after instance update. Test 23:59:59 and exactly 24 h, clock fraud, injection and foreign goal.
DONE WHEN: One log and correct sum after any replay. Feed never exposes deleted or foreign data.

### S29 - Build Today, checklist and offline reconciliation
kind: REQUIRED
needs (direct inputs): S08, S13, S15, S27, S28
feeds (used by): S30, S31, S45
decisions/gates: none
SCOPE / PATHS: android/app/src/main/kotlin/<namespace>/feature/today, android/app/src/main/kotlin/<namespace>/feature/goals, android/app/src/main/kotlin/<namespace>/core/sync, Room schemas. (+ their tests, registrations, verification scripts, records.) New dependencies — none. No live deployment.
BUILD: Build daily checklist, private feed and goal management with add, edit, delete and honest pending state.
ANDROID: Keep pending logs encrypted and namespaced. Persist client_uuid before first send. WorkManager drains in order with constraints. Hoist drafts and scroll, cancel old generation. Reflect stale date and conflict resolution. No main-thread I/O.
BACKEND: No backend behavior change.
DATABASE: Room owner/date indexes, pending fingerprint and version. Retain failed operation until corrected or discarded. Test migrations.
API: Use /me/today, /me/feed, /goals and /logs contracts. Server date rollover conflict requires review. Never silently change day.
SECURITY: No permanent shared cache. Revalidate subject and date before upload and purge on logout.
EDGE CASES: Offline past midnight, revoked session, app killed after send, rotation during save and changed target.
TESTS EXPECTED: Exercise airplane mode → restart → reconnect, stale update rollback, duplicate taps and UI with empty/error/large lists.
DONE WHEN: One confirmed log per key. Pending entries never inflate official progress. A stale date requires explicit user action.

### S30 - Reconcile streaks and kept-day history
kind: REQUIRED
needs (direct inputs): S06, S15, S27, S28, S29
feeds (used by): S31, S42, S52, S58, O3, O4, O5, S63
decisions/gates: none
SCOPE / PATHS: backend/app/domains/goals/streaks, backend/app/jobs/streaks, android/app/src/main/kotlin/<namespace>/feature/today, backend/migrations/versions/. (+ their tests, registrations, verification scripts, records.) New dependencies — none. No live deployment.
BUILD: Calculate consecutive kept dates on closed local days, surface current streak and repair from the earliest revised day.
ANDROID: Label current and closed dates distinctly. Refresh after a confirmed edit. Never increment streak locally. No main-thread I/O.
BACKEND: Run at local boundaries using scheduler and revision events. Compute from live instances and applicable schedules. Compare-and-swap watermark under goal lock.
DATABASE: goal_days unique(goal,date) with kept and revision, streak_state per goal with last_streak_update_date and count ≥0. Index earliest dirty date. Test real runtime roles.
API: GET /goals/{id}/history?cursor= → date, kept, amount, target, streak, projection_version. Extend Today additively.
SECURITY: Private aggregates only. Ignore deleted goals/logs. No new sharing or scoring.
EDGE CASES: Late correction after boundary, spring and fall clock changes, two workers and replay after failed commit.
TESTS EXPECTED: Use fixed schedules, edit yesterday, delete earlier winning log, rerun jobs twice and compare with full recalculation.
DONE WHEN: Persisted streak and history match independent recomputation. No duplicate increments.

### S31 - Checkpoint · local days and offline writes
kind: REQUIRED - CHECKPOINT
needs (direct inputs): S15, S26, S27, S28, S29, S30
feeds (used by): S32, S43, S61, S62
decisions/gates: none
SCOPE / PATHS: quality/e2e/growth, quality/fixtures/time, backend/tests/integration/growth. (+ their tests, registrations, verification scripts, records.) New dependencies — none. No live deployment.
BUILD: Verify personal growth through real Android, API, PostgreSQL and two workers with a controlled clock.
ANDROID: Cross midnight offline, rotate during sync, switch account and restore persisted state.
BACKEND: Trace an edited log from request through instance, streak, feed and outbox.
DATABASE: Force rollback after each multi-table write. Explain query plans for feed and history using realistic cardinality.
API: Check old DTO compatibility, duplicate semantics and per-user date labels.
SECURITY: Cross-owner access, deleted rows, clock tampering, actor context after pooled reuse.
EDGE CASES: Travel, DST, late replay, duplicated schedule and partial response.
TESTS EXPECTED: Execute date table for Kolkata, New York and Kathmandu plus process interruption and prior checkpoints.
DONE WHEN: One canonical activity history, correct local dates and no divergence across API, UI and recalculated state.


---

## PHASE: Consent, digital wellbeing and recovery

### S32 - Create versioned accountability contracts
kind: REQUIRED
needs (direct inputs): S17, S19, S22, S24, S31
feeds (used by): S33, S34, S36, S37, S39, S40, S43, S49, O2, O5, S64, S72
decisions/gates: D08 (OPEN until owner approves exact wording)
SCOPE / PATHS: backend/app/domains/consent, backend/app/core/authorization, backend/app/jobs/revocation, backend/migrations/versions/. (+ their tests, registrations, verification scripts, records.) New dependencies — none. No live deployment.
BUILD: Implement scoped doer offers, helper decisions, replacement, expiry and unilateral revocation. Separate a grant to act from permission to see data.
The blueprint example is one explicitly selected helper, Instagram, up to 30 minutes twice daily. Test it as a fixture, never as an implicit grant. Compile signed-off conditions into a typed allowlist. Never evaluate free text or executable conditions. No policy P1/P2 clearance exists yet.
ANDROID: No live device collection. Prepare scoped DTOs.
BACKEND: Lock membership and version on use. Centralize grant evaluation using current time, action, subject, helper, app and conditions. Revoke on block/exit. Invalidate pending deliveries, sockets, actions and reads. Register revocation handlers.
DATABASE: contracts, contract_versions, contract_scopes, hidden_apps, consent_events. Unique live grant per circle/doer/helper and exact version scope. Same-circle composite FKs. Query-level projection and RLS. Test real runtime roles.
API: POST /circles/{id}/contracts(helper,scopes,conditions,expires_at), GET /me/contracts, POST /contracts/{id}/accept, /decline, /revoke, /replace under contract. PUT /me/hidden-apps.
SECURITY: Deny missing conditions, self-grant and scope expansion. Protected capability flags override even valid grants. No monitoring enabled.
EDGE CASES: Accept stale offer after replace, revoke during replay, membership rejoin and app hidden after acceptance.
TESTS EXPECTED: Test every scope individually, old versions, query projections, removal, concurrent acceptance/revoke and direct SQL.
DONE WHEN: Next authorized lookup after revocation denies access. No old membership or hidden app regains visibility.

### S33 - Build the doer and helper consent controls
kind: REQUIRED
needs (direct inputs): S13, S20, S32
feeds (used by): S34, S35, S41, S43
decisions/gates: none
SCOPE / PATHS: android/app/src/main/kotlin/<namespace>/feature/consent, android/app/src/main/kotlin/<namespace>/core/sync, android/app/src/main/kotlin/<namespace>/core/navigation. (+ their tests, registrations, verification scripts, records.) New dependencies — none. No live deployment.
BUILD: Expose offer preview, exact helper acceptance, decline, active grants, hiding, modification and prominent revocation. Show unavailable capabilities honestly.
ANDROID: Default scopes off. Show who can see or do what, expiry and conditions. Confirm version. On withdrawal stop local effects, clear data and prioritize retry. Never report server success offline. No main-thread I/O.
BACKEND: Use existing live policy service. No broadened API.
DATABASE: Store encrypted minimal pending revocation ID only. Do not cache helper telemetry.
API: Bind contracts and hidden-apps DTOs. Unknown scope → deny, stale version → load latest.
SECURITY: No automatic sharing via onboarding or rotation. Keep device names and private apps out of analytics.
EDGE CASES: Connectivity lost just before revoke, concurrent new offer, expired session, process death and changed permissions.
TESTS EXPECTED: Compose/MockWebServer flows, accessibility, compare exact scope preview with request and retry after kill.
DONE WHEN: User can understand and withdraw each grant. Stale or offline UI never implies currently authorized peer monitoring.

### S34 - Assign available accountability partners
kind: REQUIRED
needs (direct inputs): S06, S15, S19, S22, S32, S33
feeds (used by): S37, S38, S41, S43
decisions/gates: D09 (OPEN until owner approves exact wording)
SCOPE / PATHS: backend/app/domains/partners, backend/app/jobs/partners, android/app/src/main/kotlin/<namespace>/feature/partners, backend/migrations/versions/. (+ their tests, registrations, verification scripts, records.) New dependencies — none. No live deployment.
BUILD: Support availability and rotating helpers. Recalculate at daily boundary or withdrawal, including the five-member case.
ANDROID: Opt into availability, show current assignment or no helper and provide withdrawal. No inferred monitoring access. No main-thread I/O.
BACKEND: Filter valid accepted grants before selection. Serialize candidate loads by helper/day across circles, use deterministic tie-break and prevent self-selection.
DATABASE: helper_availability, partner_assignments unique active(doer,circle), helper_day_load guarded by approved cap. Reference grant version and membership period. Test real runtime roles.
API: PUT /me/availability(circle_id,date,available), GET /me/assignments → scoped partners and expiry.
SECURITY: Only assigned parties see pair details. Never grant new scope. Recheck on every action.
EDGE CASES: All helpers unavailable, simultaneous assignment from two circles, revoked grant and repeated clock bucket.
TESTS EXPECTED: Run deterministic rotation over five people, workload ties, opt-out and simultaneous scheduler replicas.
DONE WHEN: No helper exceeds approved load. No unauthorized substitute. A doer can continue alone.

### S35 - Measure private Android usage safely
kind: REQUIRED
needs (direct inputs): S02, S08, S15, S33
feeds (used by): S36, S38, S42, S43, S72, S73
decisions/gates: D10 (OPEN until owner approves exact wording)
SCOPE / PATHS: android/app/src/main/kotlin/<namespace>/feature/wellbeing, android/app/src/main/kotlin/<namespace>/core/usage, Android manifest, Room schemas. (+ their tests, registrations, verification scripts, records.) New dependencies — UsageStatsManager, AppOpsManager, existing WorkManager. No live deployment.
BUILD: Build a device-private reducer and screen. No external upload. Clearly disclose purpose before opening Usage Access settings.
Periodic WorkManager requests have a 15-minute minimum and do not guarantee exact timing. Recheck Usage Access after settings and on every worker execution. Android screen-interactive and keyguard events are indicators, not evidence of a particular human action. Never claim real-time freshness from polling.
ANDROID: Check access on resume and every read/worker. On IO query bounded overlapping events, handle API 29+, missing/unlocked data and merge split-screen intervals. Display last foreground, keyguard-hidden and screen-interactive proxies separately. Worker cadence is best effort. Stop and purge on revocation. No main-thread I/O.
BACKEND: No backend endpoint. Inject synthetic fixtures only in tests.
DATABASE: Encrypted minimal local interval summaries, observed coverage and boundary checkpoint per account/device/date. Expire raw data per retention approval.
API: UsageSnapshot(date,observed_seconds,coverage,as_of,source_generation) and private signal fields. Distinguish measured zero from unknown.
SECURITY: No broad package inventory, accessibility, overlay, raw upload, silent FGS, or baseline permission implication. Exclude sensitive data from backup and logs.
EDGE CASES: Locked boot, reboot, clock jump, event gap, duplicate transitions, multi-window, Doze, force-stop and OEM restriction.
TESTS EXPECTED: Synthetic interval oracle plus consented local emulator settings grant and revoke. Confirm no egress and no ANR. Test rotation and process kill.
DONE WHEN: Overlapping intervals count once. Denied or missing data remains unknown. Revocation stops collection without breaking other journeys.

### S36 - Validate usage summaries and scoped projections in isolation
kind: REQUIRED
needs (direct inputs): S05, S15, S32, S35
feeds (used by): S38, S41, S43, S57, S63, S72, S73
decisions/gates: none
SCOPE / PATHS: backend/app/domains/usage, android/app/src/main/kotlin/<namespace>/feature/wellbeing/peer, quality/fixtures/usage, backend/migrations/versions/. (+ their tests, registrations, verification scripts, records.) New dependencies — none. No live deployment.
BUILD: Specify real DTOs and implement only isolated test adapters for ingestion and peer display until P1. No public route, live peer transmission or production data switch.
Declare complete only with a designated bound source, approved purpose, closed day, full observed interval coverage and no gaps, clock anomaly or permission loss. Untrusted device-derived data remains self-reported. Never send raw event history. Reserve a separately tested P1 entry point for source enrollment, original source withdrawal and deferred rebinding.
ANDROID: Render clearly labeled synthetic states in tests. Keep the private local reducer disconnected. Show unavailable, hidden and stale states distinctly. No main-thread I/O.
BACKEND: Validate designated source generation, consented fields, monotonic revision, server date, elapsed-day bounds, interval coverage and freshness. Split ranking input from peer read. Do not infer truth from client claims.
DATABASE: usage_sources, usage_days unique(owner,device_generation,day), app_usage and activity_signals with separate narrow projections, live consent RLS and purge deadlines. Test data only. Test real runtime roles.
API: Reserved PUT /me/usage-days/{date}(generation,revision,observed_seconds,coverage,as_of,allowed_details), GET /contracts/{id}/usage → allowlisted summary only. Not mounted publicly.
SECURITY: Deny raw event export, hidden app inference by detail, cross-circle ID, broad totals and unapproved aggregation. No response caching.
EDGE CASES: Reordered reports, offline gaps, inconsistent totals, source change, revoked grant and false zero.
TESTS EXPECTED: Test direct role access, wrong recipient, hidden fields absent in SQL projection, replay and release route exclusion.
DONE WHEN: Only synthetic fixtures reach peer code. Policy denial wins over valid consent and an older summary cannot replace a newer one.

### S37 - Send bounded nudges and reminders
kind: REQUIRED
needs (direct inputs): S07, S22, S32, S34
feeds (used by): S38, S39, S41, S43, O1, O4, S73
decisions/gates: D12 (OPEN until owner approves exact wording)
SCOPE / PATHS: backend/app/domains/support, backend/app/jobs/notifications, android/app/src/main/kotlin/<namespace>/feature/support, backend/migrations/versions/. (+ their tests, registrations, verification scripts, records.) New dependencies — none. No live deployment.
BUILD: Send a helper-authored nudge through the consent channel. Separate a non-impersonating system reminder and a partner alert. Register expiry, revocation, reporting and contact-block handlers.
Scopes remain independent. GET /me/support includes only actions the actor may currently see. Automated escalation can request help, but a real helper must author the friend nudge. Unavailable stages do not enlarge the next grant.
ANDROID: Provide helper action with remaining allowance, inbox response and clear conflict. Do not expose restricted triggers to a real peer. No main-thread I/O.
BACKEND: Check sender, target, grant, assignment where required and quiet hours. 5/min per actor and target. Atomically consume sender and recipient counters with unique effect ID. Reject exhausted caps with Retry-After.
DATABASE: support_actions, daily_counters unique(party,kind,day,scope) and contract counters. Guarded increments and transactional outbox. Always lock party IDs in order. Test real runtime roles.
API: POST /contracts/{id}/nudges(message ≤160,version), GET /me/support. Internal reminder and partner-alert ports. Typed accepted, quota and revoked responses.
SECURITY: No spoofed sender, free-form automated message, self-action or unauthorized app detail. Preserve restricted delivery gate.
EDGE CASES: Two circles nudge simultaneously, midnight in different zones, retry after lost commit, withdrawal during delivery.
TESTS EXPECTED: Race at cap and injected rollback after first debit. Test moderation, denial, quiet hours and stale notification.
DONE WHEN: No over-cap send or double debit. A failed transaction leaves both counters unchanged.

### S38 - Run the four-stage intervention state machine
kind: REQUIRED
needs (direct inputs): S15, S34, S35, S36, S37
feeds (used by): S39, S40, S41, S42, S43, S73
decisions/gates: D11 (OPEN until owner approves exact wording)
SCOPE / PATHS: backend/app/domains/interventions, android/app/src/main/kotlin/<namespace>/feature/wellbeing/intervention, backend/app/jobs/interventions, backend/migrations/versions/. (+ their tests, registrations, verification scripts, records.) New dependencies — none. No live deployment.
BUILD: Implement deterministic stage evaluation on synthetic trusted test inputs and voluntary private reminders only. Emit a pending timeout request intent with no executable effect yet.
ANDROID: Show stage reason and dismiss for today. Use user-entered budgets and accurate stale states. No continuous background watcher. No main-thread I/O.
BACKEND: Advance monotonically per unique observation revision. Check separate scopes for reminder, help request, partner alert and timeout intent. No automated imitation of a friend. Block external telemetry-derived actions until P1.
DATABASE: intervention_rules, episodes unique(doer,app,local_date), stage_effects unique(episode,stage), dismissed_at, last_effect_at. Guard stage and outbox together. Test real runtime roles.
API: PUT /me/intervention-rules, POST /episodes/{id}/dismiss, internal evaluate(snapshot) → allowed effects. Sensitive remote routes test-only before P1.
SECURITY: Server owns external transitions, cooldowns and dismissals. No automatic escalation from missing or stale data.
EDGE CASES: One sync crosses all thresholds, late nudge, no assigned helper, revoked consent and quiet period.
TESTS EXPECTED: Use fake time at each threshold, simultaneous revisions, user dismissal, permission revoked and repeated late sync.
DONE WHEN: At most one effect per eligible stage and no escalation burst. No real device-triggered peer message leaves test scope.

### S39 - Authorize one bounded timeout per app
kind: REQUIRED
needs (direct inputs): S32, S37, S38
feeds (used by): S40, S41, S43, O2, S74, S75
decisions/gates: none
SCOPE / PATHS: backend/app/domains/timeouts, backend/app/jobs/expiry, android/app/src/main/kotlin/<namespace>/core/restrictions, backend/migrations/versions/. (+ their tests, registrations, verification scripts, records.) New dependencies — fake restriction adapter only. No live deployment.
BUILD: Implement the server lease and an isolated fake enforcement port. Do not suspend, cover or steer another real application.
Represent authorization separately from actual enforcement. A server lease is never proof the device obeyed it. If activation is uncertain, preserve the spent allowance conservatively and reconcile by the same activation ID. An override must release local control immediately.
ANDROID: Exercise override, countdown and expiry in tests. Use monotonic elapsed time bounded by server expiry. Safely release on unknown authority. No main-thread I/O.
BACKEND: Require serious eligible episode, current actor, grant version, app, duration, rate, caps and device ability. Recheck and debit once in activation transaction. Reject overlaps for now. Revocation and override terminate immediately.
DATABASE: timeout_leases partial unique active(doer,app), activation_id unique, positive start/end with duration bound, actor/day counters. Expire stale row under lock before insert. Test real runtime roles.
API: Reserved POST /contracts/{id}/timeouts(app_ref,duration_seconds,episode_id), GET /me/timeouts, POST /timeouts/{id}/override. RestrictionPort.apply/stop/status. Test router only.
SECURITY: Never restrict safety, phone, emergency, launcher, system, settings, permission, accessibility or own app. 5/min actor and target. Fail open for device control on uncertainty.
EDGE CASES: Two helpers, timeout crossing midnight, crash, clock rollback, late activation, OS denial and withdrawal offline.
TESTS EXPECTED: Run parallel fake activation, over-duration, cap boundary, restart and revoke. Assert release artifact cannot call fake success.
DONE WHEN: One active lease and one debit per activation. An override or lost authority prevents further fake enforcement.

### S40 - Bound and revalidate queued timeouts
kind: REQUIRED
needs (direct inputs): S06, S32, S38, S39
feeds (used by): S41, S43, S74, S75
decisions/gates: none
SCOPE / PATHS: backend/app/domains/timeouts/queue, backend/app/jobs/timeouts, backend/migrations/versions/, android/app/src/main/kotlin/<namespace>/feature/support. (+ their tests, registrations, verification scripts, records.) New dependencies — none. No live deployment.
BUILD: Add approved queue semantics without weakening the single active lease rule. Keep restricted behavior confined to test adapters.
ANDROID: Display waiting separately from active, cancellation and expiry reasons. Never render a queued item as a block. No main-thread I/O.
BACKEND: Enqueue only after validating request scope. Before promotion lock doer/app, re-evaluate consent, episode, cooldown, queue TTL, cap and existing lease. Override or revocation cancels affected queue.
DATABASE: timeout_queue partial unique waiting(doer,app), unique request key, FIFO created_at/id and due index. Transactional promotion and debit. No reservation counted as activation. Test real runtime roles.
API: Extend timeout response with queued, position and expires_at. POST /timeouts/{id}/cancel for entitled parties in test router.
SECURITY: No recurring extensions, no new helper rights, no consent reuse across versions.
EDGE CASES: Duplicate queue request, expiry simultaneous with release, two workers, stale queue after override.
TESTS EXPECTED: Race promotion with revoke, cap exhaustion and a second worker. Verify one receipt, deterministic order and cancellation.
DONE WHEN: No overlapping or surprise continuation. Stale or denied queue entries never consume daily quota.

### S41 - Connect the support journey on Android
kind: REQUIRED
needs (direct inputs): S23, S33, S34, S36, S37, S38, S39, S40
feeds (used by): S42, S43, O2, S73, S74, S75
decisions/gates: none
SCOPE / PATHS: android/app/src/main/kotlin/<namespace>/feature/support, android/app/src/main/kotlin/<namespace>/feature/wellbeing, android/app/src/main/kotlin/<namespace>/core/navigation, android/app/src/main/kotlin/<namespace>/core/restrictions. (+ their tests, registrations, verification scripts, records.) New dependencies — none. No live deployment.
BUILD: Integrate helper availability, permitted actions, intervention history, budget controls, quiet hours, grant withdrawal and restriction presentation.
ANDROID: Use accessible stage UI and inline explanations. Gate restricted panels behind test-only bindings. Show requested, queued, active, unavailable, dismissed and ended states accurately. Restore by authoritative lookup. No main-thread I/O.
BACKEND: Preserve server policy, routes and counters.
DATABASE: No new server storage. Clear volatile peer data on pause or denial.
API: Use committed support events and REST sync. Reject unknown or mismatched grant versions. No deep-link mutation.
SECURITY: No real last-activity, timeout or peer monitoring path. User override must work without network against local fake.
EDGE CASES: FCM delayed after override, lost app process, rotated countdown, old-account link and permission denied.
TESTS EXPECTED: Compose tests from five personas, fake clocks, duplicate taps, revoked grant on open and no background leak.
DONE WHEN: Manual approved support works without telemetry. Restricted demonstrations are unmistakably synthetic and absent from shipping paths.

### S42 - Offer voluntary breathing and focus recovery
kind: REQUIRED
needs (direct inputs): S30, S35, S38, S41
feeds (used by): S43, O3
decisions/gates: D13 (OPEN until owner approves exact wording)
SCOPE / PATHS: android/app/src/main/kotlin/<namespace>/feature/recovery, android/app/src/main/kotlin/<namespace>/feature/today, android/app/src/main/kotlin/<namespace>/feature/wellbeing, android/app/src/main/kotlin/<namespace>/core/navigation. (+ their tests, registrations, verification scripts, records.) New dependencies — none. No live deployment.
BUILD: Implement voluntary breathing, post-distraction offer, excessive-usage prompt and failed-goal recovery. Include a 20-minute focus example after one hour scrolling.
ANDROID: Drive accessible inhale/exhale and focus from monotonic elapsed time. Pause or cancel, reduced motion, no guilt, easy exit. Recompute after background or process recreation. On reboot ask to restart. No main-thread I/O.
BACKEND: No scoring, verified status, medical recommendation or new backend data.
DATABASE: Persist only encrypted local session ID, phase start, target, boot marker and daily prompt suppression. Purge on logout.
API: Local RecoveryOffer(source,date) and RecoveryState. No network dependency.
SECURITY: No intrusive full-screen intent, mandatory prompt, background polling or personal details in diagnostics.
EDGE CASES: Overlapping triggers, notification denial, reboot, clock changes, missed timing and cancellation.
TESTS EXPECTED: Test each entry independently, exact phase boundaries with fake clock, kill/resume, opt-out and screen reader.
DONE WHEN: Voluntary access always works, no duplicate daily automatic prompts and no effect on competition.

### S43 - Checkpoint · revocation and accountable support
kind: REQUIRED - CHECKPOINT
needs (direct inputs): S26, S31, S32, S33, S34, S35, S36, S37, S38, S39, S40, S41, S42
feeds (used by): S44, S55, S61, S66, S72, S75
decisions/gates: none
SCOPE / PATHS: quality/e2e/support, backend/tests/security/consent, android/app/src/androidTest. (+ their tests, registrations, verification scripts, records.) New dependencies — none. No live deployment.
BUILD: Verify the entire support chain with synthetic usage and fake enforcement. Make scope limitations explicit.
ANDROID: Kill during countdown, revoke Usage Access, test denied notifications, dismiss and recover offline. No main-thread I/O.
BACKEND: Revoke after grant read, before dispatch, during WebSocket fanout and while queued. Exercise partner rotation.
DATABASE: Inspect row policies for hidden fields and assert counters with concurrent helpers in two circles.
API: Ensure real release configuration omits restricted routes and test credentials. Confirm REST reconnection after scope change.
SECURITY: Check direct resource IDs, revoked replay and stale local cache. No covert or real peer telemetry.
EDGE CASES: No helper available, duplicate workers, Redis outage, day rollover and phone offline.
TESTS EXPECTED: Run matrix of scopes × recipient × revocation point, prior checkpoints and compiled release manifest audit.
DONE WHEN: No leak, over-cap effect or stuck fake timeout. Report P1 and P2 explicitly UNRESOLVED. This checkpoint cannot certify live support.


---

## PHASE: Challenges, evidence and adjudication

### S44 - Define challenges and participation transitions
kind: REQUIRED
needs (direct inputs): S17, S19, S22, S28, S43
feeds (used by): S45, S46, S48, S51, S52, S53, S55, S64
decisions/gates: D14, D16 (OPEN until owner approves exact wording)
SCOPE / PATHS: backend/app/domains/challenges, backend/app/jobs/challenges, backend/migrations/versions/. (+ their tests, registrations, verification scripts, records.) New dependencies — none. No live deployment.
BUILD: Create immutable terms and one invitation per selected participant. Implement decision, expiry, role projection and lifecycle cancellation. Keep unimplemented completion modes unavailable in public builds.
Implement a single transition table with explicit allowed sources, actor, deadline, lock key, destination, audit and side effect. Unknown events and terminal re-entry are rejected. Late submission at exact deadline is ineligible. Keep log target and threshold immutable on the accepted attempt.
ANDROID: No new public screens yet.
BACKEND: Validate current members, distinct reviewer, deadline, conditions, nonfinancial stakes and exactly one mode. Lock attempted decision and re-read server clock. Capture log binding at acceptance. Notify after commit.
DATABASE: challenges, challenge_attempts unique(challenge,participant), state checks, same-circle identities, nullable private goal binding constrained by mode, attempt_history unique(attempt,version). Index participant/state/deadline and reviewer. Test real runtime roles.
API: POST /circles/{id}/challenges(conditions,stakes,deadline,participant_ids,mode,proof_types or log_rule), GET /me/challenges and /attempts/{id}, POST /attempts/{id}/decision(choice,goal_id?).
SECURITY: No email or private goal disclosure. Reject self-review, blocked parties, wrong membership and unknown fields. No payment or stake transfer.
EDGE CASES: Decline versus accept, deadline equality, duplicated invitees, removal, disband and deleted participant.
TESTS EXPECTED: Race acceptance and expiry. Test invalid mode combinations, hidden goal, direct cross-circle insert and event rollback.
DONE WHEN: Exactly one decision per attempt. One participant declining cannot settle another participant.

### S45 - Build challenge creation and participation UI
kind: REQUIRED
needs (direct inputs): S20, S29, S44
feeds (used by): S50, S54, S55, S60
decisions/gates: none
SCOPE / PATHS: android/app/src/main/kotlin/<namespace>/feature/challenges, android/app/src/main/kotlin/<namespace>/core/navigation, android/app/src/main/kotlin/<namespace>/feature/inbox. (+ their tests, registrations, verification scripts, records.) New dependencies — none. No live deployment.
BUILD: Implement creator form, deadline preview, invitee selection, participation decisions and active/pending/resolved lists with clear status labels.
ANDROID: Use keyed lists, saved benign drafts and server-time countdown. Expired deadline reloads authority. Show mode-specific proof requirement or private goal selector. Hide unfinished modes outside controlled tests. No main-thread I/O.
BACKEND: No new state transition on client.
DATABASE: Persist only safe IDs and draft metadata. No private evidence in cache.
API: Bind existing requests, cursor lists and participant status. Reconcile timeout before another decision.
SECURITY: Do not expose other participants’ private goals or unauthorized actions. Support report/block controls.
EDGE CASES: Simultaneous decline, process recreation after accept, missing circle and stale deep link.
TESTS EXPECTED: Compose form, rotation, selection subsets, zero remaining time and mock timeouts plus emulator API journey.
DONE WHEN: No duplicate invitation or local victory. All visible counters use authoritative responses.

### S46 - Authorize private proof uploads
kind: REQUIRED
needs (direct inputs): S05, S07, S44
feeds (used by): S47, S48, S50, S55, S67
decisions/gates: D15 (OPEN until owner approves exact wording)
SCOPE / PATHS: backend/app/domains/media/intents, backend/app/adapters/storage, backend/app/jobs/orphans, backend/migrations/versions/, ops/compose/storage. (+ their tests, registrations, verification scripts, records.) New dependencies — boto3 S3 port, local S3-compatible test service. No live deployment.
BUILD: Implement quarantine only. Issue a 15-minute signed upload, bind exact owner, attempt, object key, checksum and length, and confirm once. No evidence consumption yet.
Ensure no combination of delayed uploads and early object deletion can recreate accessible proof. Deny all reads of quarantine keys and schedule another scan after URL expiry. Do not treat a presigned URL as single-use. Keep exact size and checksum enforced by provider and confirmed on server.
ANDROID: Document headers for isolated upload client.
BACKEND: Validate accepted attempt and deadline. Sign private conditional PUT with checksum and If-None-Match *, bind length, random key and expected MIME. Confirm via provider metadata outside DB lock then compare state under lock. Queue validation. Sweep unconfirmed, late and replaced objects repeatedly.
DATABASE: media_intents unique key and live attempt slot, type, byte bounds, digest, expires_at, state and ownership FK. Orphan and delete receipts. No binaries, URLs or GPS. Test real runtime roles.
API: POST /attempts/{id}/uploads(kind,bytes,sha256) → intent_id,url,required_headers,expires_at. POST /uploads/{id}/confirm → 202. GET /uploads/{id} → status only.
SECURITY: 5 grants/min and 30/day per actor. No public ACL, versioning, backup, read permission, path selection, bucket listing or query logging. No reissue by replay.
EDGE CASES: Upload replay after deletion, expired URL, confirm before upload, network retry, owner removed and malicious oversized payload.
TESTS EXPECTED: Test wrong digest, key swap, overwrite, rejected oversized content, two confirms and orphan job with provider fake and local object store.
DONE WHEN: Exactly one validation request for the expected object. Unconfirmed data expires. Release requires provider-level conditional write evidence.

### S47 - Inspect and sanitize media in isolation
kind: REQUIRED
needs (direct inputs): S06, S46
feeds (used by): S48, S49, S50, S55, O2, S70
decisions/gates: none
SCOPE / PATHS: backend/app/jobs/media_validation, backend/app/adapters/media, backend/app/domains/media/assets, ops/compose/validator, backend/migrations/versions/. (+ their tests, registrations, verification scripts, records.) New dependencies — pinned Pillow, FFmpeg and ffprobe in sandboxed worker. No live deployment.
BUILD: Validate bytes, dimensions and duration independently of extension, provider headers and Android metadata. Produce a new immutable sanitized object or reject and purge.
ANDROID: Expose only safe rejection codes.
BACKEND: Run unprivileged with no general network, bounded memory, CPU, wall time, temporary disk and decoder protocols. Decode image then re-encode without EXIF/GPS. Inspect decoded stream timestamps and frame ends, reject malformed, extra streams or >10.000 s. Strip metadata, revalidate output.
DATABASE: media_assets one per intent with immutable digest, sanitized private key, measured size/dimensions/duration, ready or rejected reason. Purge raw and failed outputs. Sweep unattached sanitized media at its approved expiry. Guard crash recovery. Test real runtime roles.
API: Extend upload status with validating, ready, rejected and expired. No raw media response. Emit ready event after commit.
SECURITY: No shell interpolation, unsafe deserialization, external references, path traversal or shared filesystem. No thumbnails or backups.
EDGE CASES: Forged MIME, corrupt container, decompression bomb, truncated video, orphan after worker crash and competing callbacks.
TESTS EXPECTED: Use benign synthetic files at 9.999, 10.000 and 10.001 s, incorrect metadata, GPS tags, checksum mismatch and repeated jobs.
DONE WHEN: Only revalidated safe outputs become ready. Invalid evidence earns no review timer and both failed objects and temp files are purged.

### S48 - Attach validated proof and start the review clock
kind: REQUIRED
needs (direct inputs): S44, S46, S47
feeds (used by): S49, S50, S51, S55
decisions/gates: none
SCOPE / PATHS: backend/app/domains/challenges/submissions, backend/app/jobs/review_deadlines, backend/app/domains/media/assets, backend/migrations/versions/. (+ their tests, registrations, verification scripts, records.) New dependencies — none. No live deployment.
BUILD: Consume one matching ready asset for one accepted manual attempt. Transition to waiting_review atomically and schedule review expiry. No real proof rollout yet.
ANDROID: Keep existing creation flow disabled for real evidence.
BACKEND: Lock attempt then asset, revalidate actor, mode, allowed type, deadline and recipient. Use single database timestamp sampled immediately before transition as submission time. Set review_due_at +12 elapsed hours. No timer on upload start or view.
DATABASE: submissions unique(attempt_id), unique(asset_id), reviewer FK, submitted_at, review_due_at exact interval check. Partial index waiting/due. Attach outbox, purge obligation and guarded due job. Test real runtime roles.
API: POST /attempts/{id}/submit(asset_id) → waiting_review,submitted_at,review_due_at. GET /attempts/{id} returns reviewer-safe state without media key.
SECURITY: No other user's asset, repeated attachment or guessable read. Reauthorize before replay. No client-supplied timer.
EDGE CASES: Upload valid after deadline, double submit, server crash before commit, reviewer gone or invalid proof replaced.
TESTS EXPECTED: Race deadline and submit, inject failure after scheduling, test wrong attempt, duplicate asset and timezone transition.
DONE WHEN: One linked proof and one immutable review deadline survive retries. Waiting items stay visible until resolved.

### S49 - Enforce one-time viewing and hard deletion
kind: REQUIRED
needs (direct inputs): S06, S19, S32, S47, S48
feeds (used by): S50, S51, S53, S55, O2, S63, S64, S68, S70
decisions/gates: none
SCOPE / PATHS: backend/app/domains/media/view, backend/app/adapters/storage, backend/app/jobs/purge, backend/migrations/versions/. (+ their tests, registrations, verification scripts, records.) New dependencies — streaming ASGI gateway via existing storage port. No live deployment.
BUILD: Make the reviewer the sole viewer. Mint a short-lived signed gateway access grant, require live bearer authorization and atomically redeem once. No direct reusable S3 read URL.
The privacy invariant is one authorized opening with at-most-once redemption, not proof a person saw every frame. If the player cannot use a bounded non-cached stream without range retries, stop for design review. Confirm first frame, then unlink storage promptly without granting a second fetch. Disallow logging gateway paths at CDN, proxy, APM and client.
ANDROID: Specify one unseekable transient stream and separate first-render acknowledgement. No preload or thumbnails.
BACKEND: Bind jti, sid, asset, attempt and reviewer. Check database time against review_due_at before every open regardless of job delay. One atomic claim wins. Reject ranges, replay and new grants after claim. Begin hard purge on first-frame confirmation. Bound stream to 60 s and finish from already opened protected stream only. Stop on revocation. Purge on expiry, abort, verdict or withdrawal. Invalidate CDN if present.
DATABASE: view_grants unique active asset, claimed_at, confirmed_at, lease_end, asset lifecycle and idempotent purge receipts. Deny access first, retry delete to verified absence including late uploads. Test real runtime roles.
API: POST /attempts/{id}/view-grants → signed gateway path + expiry. Authenticated GET /media/view/{opaque} no-store. POST /views/{id}/confirm → 204. Spent → 410 for entitled user.
SECURITY: Redact URL path and query even at proxy. No CDN cache, local file, admin exception or secondary grant. Audit metadata only.
EDGE CASES: Two devices, lost GET response, player retry, disconnect before ack, expired membership midstream, provider deletion failure.
TESTS EXPECTED: Race grants and reads, abort after first byte, verify no second read, expiry cleanup, purge retries, cache invalidation and no proof in backups.
DONE WHEN: At most one authorized stream starts. Bytes are inaccessible immediately on consumption. Purge completion requires storage confirmation.

### S50 - Connect capture, upload and transient review on Android
kind: REQUIRED
needs (direct inputs): S08, S45, S46, S47, S48, S49
feeds (used by): S51, S55
decisions/gates: none
SCOPE / PATHS: android/app/src/main/kotlin/<namespace>/feature/proof, android/app/src/main/kotlin/<namespace>/core/network/upload, android/app/src/main/kotlin/<namespace>/core/navigation, android/app manifest. (+ their tests, registrations, verification scripts, records.) New dependencies — Android Photo Picker, Activity Result contracts, Media3, FileProvider if capture is selected. No live deployment.
BUILD: Implement photo, screenshot and short-video choice, capture or picker, progress, confirm, validation, submit and one-use review. Use synthetic media until launch gates.
ANDROID: Use purpose-limited URI permission and bounded private temporary files for capture. Separate upload client with no API auth. No cached proof viewer. Disable seek/retry/prefetch, use single stream, acknowledge first frame and clean up on dispose/background. Protect recent tasks and screen capture with FLAG_SECURE while viewing. No main-thread I/O.
BACKEND: Preserve all server decisions. Require explicit tap to spend the view.
DATABASE: No proof in Room, saved state, thumbnails or backup. Persist only intent IDs and non-sensitive recovery state.
API: Verify allowed provider host and exact signed headers. Reconcile status on timeout. Do not repeat consumed view. Report uncertain confirmation safely.
SECURITY: No broad file access or secret query logging. Explain limits of screenshot prevention and that user-owned originals remain outside app control.
EDGE CASES: Cancelled picker, revoked URI, upload expiry, lost confirmation, rotation during view, user exits and process kill.
TESTS EXPECTED: Use synthetic image and exact-boundary clip, rotate before and during view, interrupt network and inspect cache/files, player disposal and header leakage.
DONE WHEN: A valid submission reaches waiting state. No second playback, accidental prefetch or retained app-owned proof.

### S51 - Settle human reviews and unanswered timeouts
kind: REQUIRED
needs (direct inputs): S06, S22, S44, S48, S49, S50
feeds (used by): S52, S53, S54, S55, S56
decisions/gates: none
SCOPE / PATHS: backend/app/domains/challenges/resolution, backend/app/jobs/review_deadlines, android/app/src/main/kotlin/<namespace>/feature/challenges/review, backend/migrations/versions/. (+ their tests, registrations, verification scripts, records.) New dependencies — none. No live deployment.
BUILD: Implement Pass and Fail after confirmed view. At ≥12 h without a verdict settle as passed_unreviewed, even when viewed. Share one guarded resolver and durable projection obligation.
Owner confirmed: a missing verdict still passes at 12 h, labeled unreviewed and worth 5 competitive points if selected among the three daily wins. Verified passes are worth 10. Store distinction now. Do not award anything until the authoritative projector is installed.
ANDROID: Separate viewing from voting. Show remaining review time, label automatic outcome unreviewed and never grant full verified credit. Refresh on resume. No main-thread I/O.
BACKEND: Check membership, waiting state, clock after lock and confirmed view for human decisions. At equality deadline wins. Use same routine for due job and late request. Emit purge and result revision atomically. No score UI until projection exists.
DATABASE: attempt_results unique current per attempt, result_revisions unique(attempt,revision), resolved_at, reason, qualification_date and outcome constraint. Fence due-job writes. Test real runtime roles.
API: POST /attempts/{id}/review(verdict=pass or fail,expected_version) → outcome,reason,resolved_at,revision. Late vote returns authoritative settled result or 409 reload.
SECURITY: Assigned active reviewer only. Loss of eligibility before resolution voids pending work. Never rely on device time.
EDGE CASES: Viewed without vote, never viewed, late worker, two voters, simultaneous block, expiry or duplicate job.
TESTS EXPECTED: Race vote with workers at −1 ms, equality and +1 ms, verify lost response and removal. Assert no media retained after resolution.
DONE WHEN: One terminal result and one projection input. Unreviewed never appears human verified. Both paths are retry-safe.

### S52 - Evaluate log-based challenges independently
kind: REQUIRED
needs (direct inputs): S28, S30, S44, S51
feeds (used by): S53, S54, S55, S56
decisions/gates: none
SCOPE / PATHS: backend/app/domains/challenges/log_rules, backend/app/jobs/log_evaluation, backend/app/domains/activity/hooks, android/app/src/main/kotlin/<namespace>/feature/challenges, backend/migrations/versions/. (+ their tests, registrations, verification scripts, records.) New dependencies — none. No live deployment.
BUILD: Implement approved log challenge eligibility with server evidence. Use the shared result writer without proof or unanswered-review logic.
ANDROID: Show rule, bound private goal, progress and provisional evaluation status only to the participant. Explain self-reported origin. No main-thread I/O.
BACKEND: Evaluate dates in order then logs by logged_at/id. If two attempts compete, allocate by earliest deadline then attempt ID under owner lock. Recalculate at deadline plus edit horizon. Reconcile later deletion in same transaction as projection changes.
DATABASE: log_evidence unique live log_id with attempt, version and consumption status. Index owner/date. Record qualifying date and source=log separately. No raw log text in result. Test real runtime roles.
API: Extend attempt projection with evaluating_logs, qualifying_date and safe reason. Internal evaluate(attempt,as_of). No client pass endpoint.
SECURITY: Private owner-only logs. Mark rule-checked self reports distinctly from human evidence. Missing eligibility never invokes auto-pass.
EDGE CASES: Edit at cutoff, deleted goal, double-use, concurrent snapshot, backdated logs and DST.
TESTS EXPECTED: Test threshold just below/at target, log shared across attempts, two workers, later deletion and disabled mode mix.
DONE WHEN: Deterministic pass or fail independent of reviewer. No reused credit or private log leak.

### S53 - Resolve disputes without retaining evidence
kind: REQUIRED
needs (direct inputs): S16, S17, S44, S49, S51, S52
feeds (used by): S54, S55, S56, S58, S63, S64
decisions/gates: D17 (OPEN until owner approves exact wording)
SCOPE / PATHS: backend/app/domains/disputes, backend/app/admin/disputes, backend/migrations/versions/, backend/app/jobs/disputes. (+ their tests, registrations, verification scripts, records.) New dependencies — none. No live deployment.
BUILD: Open a case, take written statements, assign an impartial admin and close with recorded rationale. Review decision history, timestamps and statements only.
Binding owner rule: review only decision history, timestamps and party statements. No retained proof, thumbnail, recovery link or evidence copy for administrators. Mark unreviewed corrections accurately.
ANDROID: Define scoped mobile presentation fields for appellant and respondent.
BACKEND: Check deadline, party, assignment, MFA, conflict and revision under lock. Keep existing result provisional. Append correction revision atomically and notify both sides. Preserve unreviewed credit class unless independently verified.
DATABASE: disputes unique attempt, case_assignments, statements unique(case,party), case_decisions unique(case), result linkage and audit. No object key, attachment FK, binary content or proof access. Test real runtime roles.
API: POST /attempts/{id}/disputes(statement), GET /disputes/{id}, PUT /disputes/{id}/statement. Private /admin/cases/disputes/{id}/decide(outcome,reason,version).
SECURITY: Only assigned staff, escaped bounded plain text, no remote URL fetch, no proof in report, admin page or backups. Log reads and decisions.
EDGE CASES: Appeal at cutoff, two admins, party deleted, inconclusive record, media already purged and re-delivery.
TESTS EXPECTED: Test authorization, unassigned staff, duplicate reversal and race with correction. Assert asset store inaccessible from admin role.
DONE WHEN: One auditable case outcome with exactly one correction obligation where required. No evidence retained or recreated.

### S54 - Separate section cleanup from appeal history
kind: REQUIRED
needs (direct inputs): S22, S45, S51, S52, S53
feeds (used by): S55
decisions/gates: none
SCOPE / PATHS: backend/app/domains/challenges/views, backend/app/jobs/challenge_cleanup, android/app/src/main/kotlin/<namespace>/feature/challenges/history, android/app/src/main/kotlin/<namespace>/feature/disputes, backend/migrations/versions/. (+ their tests, registrations, verification scripts, records.) New dependencies — none. No live deployment.
BUILD: Run a separate 12-hour list sweep at 00:00/12:00 UTC. Keep open reviews, disputes and pending work visible. Provide history, status detail, written appeal and statement UI.
ANDROID: Show active, waiting, resolved, history and dispute states. Preserve appeal links after archive. Render deleted participants exactly [Deleted User]. Remove gated UI restriction for fully tested synthetic modes only. No main-thread I/O.
BACKEND: Select terminal rows only with no open case and apply archived_at. Opening an appeal restores its visibility. Scope notifications to parties.
DATABASE: Add archived_at and active/history indexes. Never cascade from list cleanup to results, evidence, XP or dispute records. Test real runtime roles.
API: GET /me/challenges?view=active,pending,resolved or history (one value). Reuse disputes API. Cursor by immutable ordering.
SECURITY: Same authorization for history, archived links, inbox and direct requests. Clear cached names for tombstones.
EDGE CASES: Review starts a minute before sweep, appeal opens while archiving, participant deleted and duplicate cleanup.
TESTS EXPECTED: Run two sweeps, cross both clocks, open appeal on archived item, test all UI states with process restoration.
DONE WHEN: No pending item disappears. History remains authorized and list cleanup never changes result or timer.

### S55 - Checkpoint · evidence through dispute
kind: REQUIRED - CHECKPOINT
needs (direct inputs): S43, S44, S45, S46, S47, S48, S49, S50, S51, S52, S53, S54
feeds (used by): S56, S61, S66, S69, S76
decisions/gates: none
SCOPE / PATHS: quality/e2e/challenges, backend/tests/security/media, ops/runbooks/media. (+ their tests, registrations, verification scripts, records.) New dependencies — none. No live deployment.
BUILD: Run manual pass, fail, decline, expiry, no-vote pass, log evaluation, appeal and cleanup through actual services and synthetic objects.
ANDROID: Use two emulator identities, explicit one-view consumption, process interruption and no local playback after consumption.
BACKEND: Run two workers, simulate storage failure and dead-letter redrive, verify admin case context contains no media.
DATABASE: Inspect one outcome per attempt, projection obligations, orphan deletion, single redemption and rollback boundaries.
API: Contract matrix across all states and 400/401/403/404/409/410/413/415/422/429 errors.
SECURITY: Wrong user, removed reviewer, mismatched upload, signed grant replay, admin escalation and secret scanning.
EDGE CASES: Deadline races, 10.001 s media, loss before first render and revoked streaming access.
TESTS EXPECTED: Run prior regression, deterministic fake clock, actual object-store fixture and asynchronous deletion receipts. Record separate real-provider gate.
DONE WHEN: Zero duplicate outcomes or accessible spent media. Pending projection obligations enumerated for credit installation.


---

## PHASE: Weekly competition and shared routines

### S56 - Project the best three wins and lifetime progression
kind: REQUIRED
needs (direct inputs): S06, S28, S51, S52, S53, S55
feeds (used by): S57, S58, S60, S61
decisions/gates: D18, D19 (OPEN until owner approves exact wording)
SCOPE / PATHS: backend/app/domains/competition/credits, backend/app/domains/challenges/hooks, backend/app/jobs/credit_rebuild, backend/migrations/versions/. (+ their tests, registrations, verification scripts, records.) New dependencies — none. No live deployment.
BUILD: Enforce owner-confirmed 10 points for a verified pass, 5 for an unreviewed pass and three credited passes per day. Implement approved attribution, XP and badges. Install synchronous result hook and drain earlier obligations before exposing totals.
The named 10/5 credit values, maximum three scored wins daily and 30 maximum daily usage points are owner decisions. Attribution, ordering among excess wins, XP, badges and formula require the exact D18/D19 approvals. A correction may restore a previously displaced win. No bare xp_awarded boolean is sufficient when versions can change.
ANDROID: No visible totals yet.
BACKEND: Rebuild counted set under member-day lock. Demote a weaker win when a stronger one arrives. Apply only differences, including negative compensation. Log changes affecting results, appeal corrections, credit, XP, badges and outbox share transaction. Backfill in chunks with parity check.
DATABASE: credit_entries unique(source_revision,member_day,component,adjustment_key), counted_attempts unique(day,slot 1–3) and attempt, member_days unique(circle,principal,date), xp_balances and badge_grants. Guard 0–30 win points and nonnegative XP. Test real runtime roles.
API: Internal reconcile_day(member,circle,date,cause_id) → counted IDs, XP delta and revision. No client award endpoint.
SECURITY: Service-only credit writes. Hide other members’ underlying goals and source material. No money ledger.
EDGE CASES: Fourth pass displaces unreviewed result, two circles, reversed fail, worker retry and correction while backfill runs.
TESTS EXPECTED: Fixture 10+5+5=20, then verified fourth →25, reverse the fourth →20. Independently recompute each fixture. Replay and compare from scratch.
DONE WHEN: Daily cap 30 challenge points. Reconciliation and a clean rebuild agree for every revision with zero duplicate awards.

### S57 - Calculate usage bonuses and daily totals
kind: REQUIRED
needs (direct inputs): S15, S36, S56
feeds (used by): S58, S60, S61, S72, S73
decisions/gates: none
SCOPE / PATHS: backend/app/domains/competition/daily, backend/app/jobs/daily_scores, backend/migrations/versions/. (+ their tests, registrations, verification scripts, records.) New dependencies — none. No live deployment.
BUILD: Implement the approved decreasing bonus up to 30 per complete day. Keep real usage input gated by P1. Record provenance and availability without sharing app details.
ANDROID: No new screen. Define stable daily breakdown DTO.
BACKEND: For approved 360-minute proposal use integer floor(30 × max(0,21600 − observed_seconds) / 21600). Owner changed formula requires updated fixtures first. Unknown, revoked or incomplete means bonus unavailable, zero bonus contribution. Keep separate measured flag. Exclude in-progress day until closed.
DATABASE: member_days add observation_revision, bonus nullable 0–30, availability, total 0–60 and policy_version. Update under same day lock. Deduplicate score batches and stale observation events. Test real runtime roles.
API: GET /me/scores/{date}?circle_id= → wins,win_points,usage_available,usage_points nullable,total,version,provisional. Peer board never returns raw usage.
SECURITY: Only active self and circle. Do not award for bypassed collection. Deny impossible values and honor privacy withdrawal.
EDGE CASES: Permission off, genuine observed zero, partial telemetry, duplicated source generation and timezone boundary.
TESTS EXPECTED: Complete 0, 180, 360 and 500 min → 30,15,0,0. Missing → null. Race score worker and verdict correction.
DONE WHEN: Unknown is never measured zero. Total ≤60 per day and independent recomputation matches.

### S58 - Reset weekly standings without losing corrections
kind: REQUIRED
needs (direct inputs): S15, S30, S53, S56, S57
feeds (used by): S59, S60, S61, O4, S63
decisions/gates: none
SCOPE / PATHS: backend/app/domains/competition/weeks, backend/app/jobs/week_close, backend/migrations/versions/. (+ their tests, registrations, verification scripts, records.) New dependencies — none. No live deployment.
BUILD: Create weekly windows, provisional or settled history and visible rank. Start a fresh week without resetting permanent XP. Handle unresolved prior-week reviews.
Use approved local-day labels. Never mix prior-week qualification dates with resolution time. Display an explicit provisional status if a timezone is still completing Sunday. At each member's Monday midnight the new period begins independently. Include new entrants in individual scores from actual join date, never retroactively.
ANDROID: Keep stable date and time format.
BACKEND: Group member-local dates by Monday key. Freeze eligible member/zone snapshot, sum up to seven dates, indicate uneven cutovers, use dense ranks. Reconcile late proof, log edit or dispute by original qualification date. Recompute published revision rather than credit current week.
DATABASE: competition_weeks unique(circle,week_start), week_members unique(week,user), standings unique(week,user,revision) with points 0–420, closure and correction records. Leaderboard score-desc index. Test real runtime roles.
API: GET /circles/{id}/rankings?week=&cursor= and /rankings/weeks under circle → rank,score,revision,provisional,week_key. GET /me/progression → XP,badges.
SECURITY: Live members only, contact policy applied before ranking and pagination. No raw usage, private activity or evidence.
EDGE CASES: Sunday proof approved Monday, DST, equal scores, provisional dispute, withdrawn member and missed scheduler.
TESTS EXPECTED: Run two weekly jobs, compare all seven dates including 23/25-hour days. Verify ties 1,1,2 and immutable prior revisions.
DONE WHEN: Fresh scores start at zero. Prior-week adjustment affects the right week only. No duplicate close or permanent award.

### S59 - Compete in consenting pairs and teams
kind: REQUIRED
needs (direct inputs): S19, S22, S58
feeds (used by): S60, S61, S64
decisions/gates: none
SCOPE / PATHS: backend/app/domains/competition/teams, backend/app/jobs/rosters, backend/migrations/versions/. (+ their tests, registrations, verification scripts, records.) New dependencies — none. No live deployment.
BUILD: Support weekly opt-in pair and team rosters, invitations and decisions. Lock accepted eligible members at start. Keep rankings separate by format.
ANDROID: Define roster controls for the upcoming board.
BACKEND: Validate current membership, no conflicts and approved size. Incomplete roster remains ineligible. Use exact rational sum/count for comparison, round for display only. Preserve denominator on exit and remove withdrawn member points.
DATABASE: teams, team_invites, week_rosters and roster_members unique(circle,week,member). Snapshot size and format. Guard capacity by row lock and composite membership FK. Test real runtime roles.
API: POST /circles/{id}/teams(format,week,member_ids), GET /me/team-invites, POST /team-invites/{id}/decision, rankings?format=individual,pair or team.
SECURITY: No silent enrollment, cross-circle invitations, blocked pairs or team access to individual telemetry.
EDGE CASES: Concurrent accept in two rosters, too few members, departure, deletion, smaller team and late invitation.
TESTS EXPECTED: Compare pair and team means for unequal sizes, exact ties, conflicting invitations and malformed roster updates.
DONE WHEN: No double enrollment. Removing a low-scoring member cannot improve average by shrinking the locked denominator.

### S60 - Present rankings, badges and scoring explanations
kind: REQUIRED
needs (direct inputs): S20, S45, S56, S57, S58, S59
feeds (used by): S61
decisions/gates: none
SCOPE / PATHS: android/app/src/main/kotlin/<namespace>/feature/rankings, android/app/src/main/kotlin/<namespace>/feature/challenges, android/app/src/main/kotlin/<namespace>/core/navigation. (+ their tests, registrations, verification scripts, records.) New dependencies — none. No live deployment.
BUILD: Expose the primary hook from the main graph. Show weekly numerical ranks, individual, pair and team views, history, invite decisions, XP and badges.
ANDROID: Use keyed LazyColumn and LazyRow, an accessible daily progress indicator, rank changes, visible best-three cap, separate verified/unreviewed labels, missing usage, provisional status and breakdown. Gracefully handle closed week and refresh conflicts. No main-thread I/O.
BACKEND: Reuse exact score endpoints. Never infer rewards in Compose.
DATABASE: Retain only safe selection and revision metadata. Drop cached board on leave or block.
API: Use cursor ordering and revision-aware reload. Unknown score reason → unavailable. Handle current and previous week.
SECURITY: No public leaderboard, raw usage or inferred peer activity detail. No user-specific score in notification preview.
EDGE CASES: Two pages spanning rank update, old deep link, permission denial, process death and appeal revision.
TESTS EXPECTED: Compose snapshots and emulator drill from result to board, invitation acceptance and weekly rollover. Compare UI to API fixtures.
DONE WHEN: All visible totals equal approved server breakdown. No premature reward or stale ranking after exit.

### S61 - Checkpoint · competition correctness under retries
kind: REQUIRED - CHECKPOINT
needs (direct inputs): S31, S43, S55, S56, S57, S58, S59, S60
feeds (used by): S62, S66, S69, S76
decisions/gates: none
SCOPE / PATHS: quality/e2e/rankings, quality/fixtures/scores, backend/tests/integration/competition. (+ their tests, registrations, verification scripts, records.) New dependencies — Hypothesis for generated invariants. No live deployment.
BUILD: Implement an independent scoring oracle using fixtures and compare online projections, batch repair, history and UI.
ANDROID: Emulator weekly reset, capped wins, appeal changes, ties, unreviewed distinction and missing usage.
BACKEND: Replay all events out of order. Race result, deletion, dispute, midnight and deadline. Assert bounded query counts.
DATABASE: Compare live tables with rebuild from source records. Validate indexes using EXPLAIN (ANALYZE, BUFFERS) in staging-sized test DB.
API: Check numeric, rounding, pagination, provisional and visibility contracts.
SECURITY: Try spoofed points, wrong circle and disabled usage. No score path accepts Android totals.
EDGE CASES: Max 60/day, 420/week, 12 h extends past Sunday and 24 h edit extends past midnight.
TESTS EXPECTED: Use 10+10+5 and 180 min → 40. A fourth verified replaces 5 →45. Remove that verified →40. Repeat events twice. Verify XP and badge reversal.
DONE WHEN: Independent oracle, database, API and UI agree. No duplicate award or missing-data bonus. Live usage gate still separate.

### S62 - Synchronize shared rituals
kind: REQUIRED
needs (direct inputs): S15, S19, S22, S24, S31, S61
feeds (used by): O1, O2, O3, O4, O5, S63, S66, S76
decisions/gates: D20 (OPEN until owner approves exact wording)
SCOPE / PATHS: backend/app/domains/rituals, backend/app/jobs/rituals, android/app/src/main/kotlin/<namespace>/feature/rituals, backend/migrations/versions/. (+ their tests, registrations, verification scripts, records.) New dependencies — none. No live deployment.
BUILD: Create, invite, accept, decline, start, self-check and close synchronized routines. Offer phone-free dinner, morning workout, bedtime, weekend detox and evening study as examples.
Register reporting, privacy, cancellation and retention hooks. Reminders are best-effort. The server clock governs check-in independently from delivery. Never assume the phone or another app can be forcibly controlled by a ritual.
ANDROID: Display local time and organizer zone, participants, countdown, opt-out, cancellation and delayed-sync state. No forced lock or implied completion. No main-thread I/O.
BACKEND: Expand finite recurrence into unique UTC occurrences. One server window per event. Recheck participants before notices and check-in. Cancel if insufficient consent.
DATABASE: rituals, ritual_members, occurrences unique(series,starts_at), checkins unique(occurrence,member). Bound duration and index due times. Test real runtime roles.
API: POST /circles/{id}/rituals, GET /me/rituals, POST /rituals/{id}/decision or /cancel, POST /occurrences/{id}/check-in.
SECURITY: Only invitees and active members. Terms, reporting, blocks and revocation apply. No access to private device data.
EDGE CASES: Different zones, organizer exit, late push, duplicate check-in, DST gap, repeated hour and unaccepted invitation.
TESTS EXPECTED: Two emulators in different zones plus worker retry. Verify each example, canceled recurrence and attempted credit mutation.
DONE WHEN: Both clients see the same absolute window. One check-in each. No unintended competition effect.


---

## PHASE: Optional relationship features

### O1 - Acknowledge a helper privately
kind: OPTIONAL (not selected - skip)
needs (direct inputs): S22, S37, S62
feeds (used by): S63, S66, S76, S77
decisions/gates: C1 (OPEN until owner approves exact wording)
SCOPE / PATHS: backend/app/domains/support/thanks, android/app/src/main/kotlin/<namespace>/feature/support, backend/migrations/versions/. (+ their tests, registrations, verification scripts, records.) New dependencies — none. No live deployment.
BUILD: Implement only the selected thank-you moment. Doer taps “That helped” on a delivered nudge.
ANDROID: Show non-coercive action, confirmed state and warm note to helper. No public counters. No main-thread I/O.
BACKEND: Recheck current contact and event scope and send one personalized safe template through inbox.
DATABASE: thanks unique(support_action,doer), helper FK, deleted-user cleanup and RLS. Test real runtime roles.
API: POST /support/{id}/thanks → acknowledgment. Duplicate yields same record.
SECURITY: No usage details or implied proof. Blocked and revoked contacts cannot receive.
EDGE CASES: Double tap, delayed delivery, revoked helper and deleted action.
TESTS EXPECTED: Two users, wrong doer, repeat and revoke while queued.
DONE WHEN: One warm note reaches only the entitled helper. Off configuration has no route.

### O2 - Attach a short friend voice note
kind: OPTIONAL (not selected - skip)
needs (direct inputs): S32, S39, S41, S47, S49, S62
feeds (used by): S63, S66, S76, S77, S75
decisions/gates: C2 (OPEN until owner approves exact wording)
SCOPE / PATHS: backend/app/domains/support/voice, backend/app/jobs/media_validation, android/app/src/main/kotlin/<namespace>/feature/support/voice, backend/migrations/versions/. (+ their tests, registrations, verification scripts, records.) New dependencies — Android MediaRecorder and contextual RECORD_AUDIO permission. No live deployment.
BUILD: Enable a separately consented ≤10 second friend recording for the blocking screen. Use the existing secure media pipeline with distinct purpose.
ANDROID: Record only while visible after permission. Cancel on background. Use tap-to-play and neutral text fallback. Test screen only until P2. No main-thread I/O.
BACKEND: Validate actual audio type, duration and size. Bind active helper, doer, grant and timeout. Separate grant and purge paths from challenge evidence.
DATABASE: voice_notes unique active contract, asset-purpose FK and TTL. Enforce one-use deletion and revocation. Test real runtime roles.
API: POST /contracts/{id}/voice-uploads and /voice-confirm under contract. Reuse authorized stream machinery with voice purpose only.
SECURITY: No general voice chat, autoplay, microphone service, proof reuse or permission pressure.
EDGE CASES: Denied microphone, partial recording, expired grant, missing note and interrupted stream.
TESTS EXPECTED: Test 10.000/10.001 s, wrong purpose, double playback, fallback and purge.
DONE WHEN: Only designated doer can play once. No recording continues in background. Require real P2 integration before optional release.

### O3 - Present a kind comeback after a lapse
kind: OPTIONAL (not selected - skip)
needs (direct inputs): S30, S42, S62
feeds (used by): S63, S66, S76, S77
decisions/gates: C3 (OPEN until owner approves exact wording)
SCOPE / PATHS: android/app/src/main/kotlin/<namespace>/feature/recovery/comeback, backend/app/domains/goals/history. (+ their tests, registrations, verification scripts, records.) New dependencies — none. No live deployment.
BUILD: Offer the approved best-three view and a smaller achievable goal without guilt or permanent goal modification.
ANDROID: Show fewer dates when history is short, accessible copy and an optional temporary target. Preserve dismiss state. No main-thread I/O.
BACKEND: Query only own history with deterministic ordering. No scoring mutation.
DATABASE: Reuse goal_days with live filters. Store only local temporary selection.
API: GET /goals/{id}/comeback → dates and suggested_target. No official PATCH.
SECURITY: Owner only. No shared history, negative comparison or medical claim.
EDGE CASES: No previous kept date, tie, target one, deleted goal and timezone change.
TESTS EXPECTED: Fixed history ordering, empty states, dismiss/recreate and assert ledger unchanged.
DONE WHEN: Correct suggestions and no change to streak, XP, original target or visibility.

### O4 - Generate a private round-end recap
kind: OPTIONAL (not selected - skip)
needs (direct inputs): S30, S37, S58, S62
feeds (used by): S63, S66, S76, S77
decisions/gates: C4 (OPEN until owner approves exact wording)
SCOPE / PATHS: backend/app/domains/recaps, android/app/src/main/kotlin/<namespace>/feature/recaps, backend/app/jobs/recaps, backend/migrations/versions/. (+ their tests, registrations, verification scripts, records.) New dependencies — Android Sharesheet and restricted FileProvider. No live deployment.
BUILD: Provide a separate 14-day personal round with preview and explicit export. Do not depend on thank-you or reward options.
ANDROID: Show days, days kept and permitted contributions. Default to anonymized helper. Recheck before export. Delete temporary share artifact. No main-thread I/O.
BACKEND: Derive approved aggregates, authorize helper display separately and rebuild after deletion. Never publish automatically.
DATABASE: rounds unique(user,start_date), recap consents and revision. No persistent image blob. Test real runtime roles.
API: GET /me/recaps/{round}, PUT /recaps/{round}/name-consent for named helper. Return sanitized statistics only.
SECURITY: Warn that external shares cannot be recalled. Strip metadata, use limited URI permission and no raw evidence.
EDGE CASES: Helper withdraws before export, incomplete round, no due goals and regenerated history.
TESTS EXPECTED: Test the example 14 days, 11 kept, Asha helped 6 times with permission and redacted without. Check no automatic export.
DONE WHEN: Only intended fields share. Weekly standings remain independent.

### O5 - Unlock a real-life plan with a helper
kind: OPTIONAL (not selected - skip)
needs (direct inputs): S22, S30, S32, S62
feeds (used by): S63, S66, S76, S77
decisions/gates: C5 (OPEN until owner approves exact wording)
SCOPE / PATHS: backend/app/domains/plans, backend/app/jobs/plans, android/app/src/main/kotlin/<namespace>/feature/plans, backend/migrations/versions/. (+ their tests, registrations, verification scripts, records.) New dependencies — none. No live deployment.
BUILD: Allow consensual call, walk or chai plan selection and unlock at approved kept-day threshold. No transactions or scheduling outside the app.
ANDROID: Display invitation, acceptance, progress, cancellation and one unlock. Keep plan text private. No main-thread I/O.
BACKEND: Evaluate distinct closed eligible days from goal facts directly. Recheck helper relationship. Cancel pending on withdrawal. Do not rely on recap implementation.
DATABASE: plans, plan_members and plan_unlocks unique(plan_id), guarded accepted state and daily inputs. Test real runtime roles.
API: POST /plans(helper_id,kind), POST /plans/{id}/decision or /cancel, GET /me/plans.
SECURITY: No payment, location, calendar, automatic call or debt implied.
EDGE CASES: Repeated scheduler, corrected day, deleted helper, no goals and withdrawn acceptance.
TESTS EXPECTED: Boundary 6 vs 7 kept dates, duplicate unlock replay, unauthorized read and disabled feature check.
DONE WHEN: One mutually accepted plan unlocks once. No external action or competitive effect.


---

## PHASE: Erasure, operations and release engineering

### S63 - Enforce retention across every store
kind: REQUIRED
needs (direct inputs): S06, S17, S25, S30, S36, S49, S53, S58, S62
feeds (used by): S64, S66, S71
decisions/gates: D21 (OPEN until owner approves exact wording)
SCOPE / PATHS: backend/app/core/lifecycle, backend/app/jobs/retention, all installed domain lifecycle handlers, ops/runbooks/retention, backend/migrations/versions/. (+ their tests, registrations, verification scripts, records.) New dependencies — none. No live deployment.
BUILD: Register an owner, retention clock, dependent records, disposition and verification query for every durable type, including installed optional features. Cover expired registration, uploads, proof, chat, soft-deleted goals/logs, inbox, usage and accounts.
Inspect each C1–C5 and O1–O5 decision. Omitted or explicitly deferred options must have no active route, worker or data processing. Selected options require verified implementation, lifecycle registration and regression evidence before this step.
ANDROID: Clear expired Room, files, preferences, encrypted caches and notification payloads. Do not depend on opening a screen.
BACKEND: Run bounded chunked purge with locks, retries and provider acknowledgments. Preserve only permitted minimal progression baselines after detailed source expiry. No recomputation from erased identity. Legal obligations require explicit review before live use.
DATABASE: retention_runs, purge_receipts, projection baselines with no personal detail. Map FK order, tombstones, indexes and archive boundaries. Keep visibility filters immediate. Test real runtime roles.
API: Internal purge(kind,horizon,cursor) and inventory audit. No public purge-by-ID shortcut.
SECURITY: No privileged bypass through generic admin. Keep proof purge immediate and separate from ordinary retention periods.
EDGE CASES: Purge racing correction, still-open dispute, outage, missing optional handler, long backup horizon and late uploads.
TESTS EXPECTED: Age fixtures past each horizon, run twice, inspect SQL, files, cache and provider receipts. Fail CI for any unclassified table or bucket.
DONE WHEN: Every installed store is accounted for. Expired content stays absent and allowed lifetime XP survives normal history expiry.

### S64 - Delete accounts with a recoverable cascade
kind: REQUIRED
needs (direct inputs): S11, S19, S32, S44, S49, S53, S59, S63
feeds (used by): S65, S66, S68
decisions/gates: none
SCOPE / PATHS: backend/app/domains/erasure, backend/app/jobs/erasure, backend/app/core/authorization, backend/migrations/versions/. (+ their tests, registrations, verification scripts, records.) New dependencies — none. No live deployment.
BUILD: Preflight all owned circles. Require transfer or disband, then fresh reauthentication. Mark deleting, revoke sessions, grants, actions, device bindings and access atomically. Execute idempotent purge graph.
ANDROID: Provide deletion receipt contract for next step.
BACKEND: Order cleanup for goals, instances, logs, feed, messages, reactions, nudges, grants, notifications, activity, usage, scoring, XP, badges, participants, proof, cases, rituals, optional data and processors. Recompute rosters and other affected outputs. Void unresolved eligibility and retain only anonymous challenge participation.
DATABASE: erasure_requests and tasks unique(request,handler), opaque tombstone principal and separate minimal erasure journal. Prevent new ownership or writes while deleting. Delete identifying mappings and content, never leave raw identifier in outbox. Test real runtime roles.
API: GET /me/deletion-impact → ownership blockers. POST /me/deletion(fresh_auth) → 202 opaque receipt or 409 transfer_required. Reconcile via an expiring high-entropy receipt, no account lookup.
SECURITY: No new data after deleting state, including old workers and presigned uploads. Revoke before purge. Verify provider absence before done. Never resurrect identity by email reuse.
EDGE CASES: Concurrent ownership transfer, crash after deactivation, unavailable provider, repeated request after logout and deleted reviewer.
TESTS EXPECTED: Delete a fully populated synthetic account, retry each task after crash, inspect all stores and public/peer views. Test same email re-registration with new ID.
DONE WHEN: Other users see [Deleted User] where required. No orphan personal content. Receipt never reports completion before all mandated checks.

### S65 - Deliver deletion in the app and on the web
kind: REQUIRED
needs (direct inputs): S13, S19, S20, S64
feeds (used by): S66, S70
decisions/gates: none
SCOPE / PATHS: android/app/src/main/kotlin/<namespace>/feature/profile/deletion, backend/app/domains/erasure/web, ops/runbooks/deletion. (+ their tests, registrations, verification scripts, records.) New dependencies — server-rendered templates via existing dependency. No live deployment.
BUILD: Implement independently discoverable in-app deletion and public web initiation path with verified ownership, shared cascade and explicit explanations.
ANDROID: Show impact, transfer/disband links, fresh auth, irreversible confirmation, pending status and local wipe on acceptance. No false successful deletion while offline. No main-thread I/O.
BACKEND: Use narrow verified email challenge for web requests, generic responses, safe CSRF, no account enumeration. Provide secure receipt status and procedure for lost device and owner blockers.
DATABASE: Reuse erasure and purpose-bound OTP records. No second account system.
API: GET /delete-account public information and form. POST /delete-account/request and /delete-account/verify plus confirmed request. GET /v1/erasure-status with receipt in header.
SECURITY: No deletion by GET, leaked receipt, forwarded link alone or unverified email. Rate-limit, redact and require deliberate confirmation.
EDGE CASES: Offline app, forgotten password, expired code, multiple circles, repeated submit and partial purge.
TESTS EXPECTED: Run two entry paths, unowned and owned cases, recovery, Android kill and browser CSRF tests.
DONE WHEN: Both paths use one accountable workflow. Old sessions, protected back stack, local cache and push tokens are unusable.

### S66 - Checkpoint · erasure and revocation across domains
kind: REQUIRED - CHECKPOINT
needs (direct inputs): S43, S55, S61, S62, S63, S64, S65
feeds (used by): S67, S71, S76, S77
decisions/gates: none
SCOPE / PATHS: quality/e2e/privacy, backend/tests/security/lifecycle, ops/runbooks/privacy. (+ their tests, registrations, verification scripts, records.) New dependencies — none. No live deployment.
BUILD: Test with a leader, doer, helper, reviewer, disputed result, media, pending events, team, ritual and each installed option.
ANDROID: Inspect files, Room, notification tray, cache and key material after deletion and account switch. Verify stale peers refresh tombstones.
BACKEND: Block deletion before transfer, then race an accepted deletion against outbox delivery, active view, login and scheduled credit.
DATABASE: Verify live filters and hard media deletion independent of metadata retention. Compare inventory and FK reachability.
API: Attempt old IDs, signed grants, receipts, cursors, sockets and new account using old email.
SECURITY: Scan audit, telemetry, CDN, object store and admin pages for canary personal data. No identity reconstruction.
EDGE CASES: Worker unavailable, late upload, partial cascade, tombstone rendering, repeated requests and processor delay.
TESTS EXPECTED: Run complete multi-user privacy suite with fault injection and prior regressions. List offline device limitations honestly.
DONE WHEN: No authorized path exposes removed information. Pending external work visibly blocks completion until reconciled.

### S67 - Define secure environments and immutable delivery
kind: REQUIRED
needs (direct inputs): S04, S06, S07, S16, S46, S66
feeds (used by): S68, S69, S70, S71
decisions/gates: D22 (OPEN until owner approves exact wording)
SCOPE / PATHS: ops/terraform, ops/compose, ops/runbooks/deploy, backend/Dockerfile, .github/workflows/stage.yml. (+ their tests, registrations, verification scripts, records.) New dependencies — Terraform, AWS ECS Fargate, ECR, ALB, RDS, S3, KMS, Secrets Manager, GitHub Actions OIDC. No live deployment.
BUILD: Build hardened reproducible images and reviewed environment plans. Separate local, CI, staging and production, including Firebase and Upstash. Do not apply infrastructure or incur spend without explicit authorization.
ANDROID: Define environment endpoints and trust boundaries. No production debug hosts.
BACKEND: Deploy API, worker, scheduler, isolated validator and private admin as separately scoped workloads. Non-root read-only runtime, resource limits, TLS, health checks, shutdown and graceful WebSocket drain.
DATABASE: Provision private encrypted RDS, automated PITR, role and connection budgets, single migration task and restore-only network. No versioned evidence storage.
API: TLS routes only, private health/admin, bounded uploads, ALB timeout compatible with heartbeat. Internal service identity by task role.
SECURITY: Least privilege, secret injection and rotation, no public bucket/database, encrypted protected state, pinned CI actions and no credentials in plans.
EDGE CASES: Partial apply, incompatible image, failed migration, secret rotation, region outage and no cloud authorization.
TESTS EXPECTED: Run image build and vulnerability scan, Compose smoke, Terraform fmt/validate and policy assertions with synthetic inputs. Review plan and rollback. Never apply as a test.
DONE WHEN: Reproducible artifact digest and reviewed infrastructure. No real data, live peer feature, destructive action or unauthorized provisioning.

### S68 - Instrument operations and exercise alerts
kind: REQUIRED
needs (direct inputs): S03, S06, S23, S24, S49, S64, S67
feeds (used by): S69, S70, S71
decisions/gates: none
SCOPE / PATHS: backend/app/core/observability, backend/app/jobs/metrics, android/app/src/main/kotlin/<namespace>/core/diagnostics, ops/dashboards, ops/runbooks/incidents. (+ their tests, registrations, verification scripts, records.) New dependencies — OpenTelemetry, CloudWatch, Sentry Android. No live deployment.
BUILD: Connect sanitized traces, crash reports, job lag, pool waits, API latency, authorization denials, socket drops, purge backlog and score reconciliation metrics.
ANDROID: Disable screenshots, replay, raw breadcrumbs and automatic PII. Use controlled debug crash, protected symbols and environment tags. No main-thread I/O.
BACKEND: Capture unhandled task error, roll back and restart unsafe process. Alert on 5xx >1% for 5 min, pool ≥80% for 5 min, unexpected socket drops >10% in 5 min, failed critical job, purge breach or ledger mismatch immediately.
DATABASE: Read bounded metrics only. No payload copies to analytics. Alarm before connection exhaustion.
API: Preserve request IDs through services and jobs. No public metrics ingress, high-cardinality user labels or health details.
SECURITY: Scrub credentials, hashes usable as secrets, raw identifiers, SQL arguments, usage and media paths before export. Separate security audits.
EDGE CASES: Alert storm, collector outage, denial spike, stuck job, duplicate delivery and absent on-call route.
TESTS EXPECTED: Inject known synthetic faults and secret canaries, inspect every sink, verify local alert receiver, deduplication and recovery.
DONE WHEN: Every alert has threshold, owner, triage, containment, recovery and redaction evidence. Provider routing still needs staging proof.

### S69 - Build signed Android and compatible backend release candidates
kind: REQUIRED
needs (direct inputs): S02, S09, S55, S61, S67, S68
feeds (used by): S70, S71, S77
decisions/gates: none
SCOPE / PATHS: android/app build types, android/gradle, .github/workflows/release.yml, ops/runbooks/release. (+ their tests, registrations, verification scripts, records.) New dependencies — Android App Bundle, Play App Signing workflow, bundletool, dependency and SBOM scanners. No live deployment.
BUILD: Define protected immutable release candidate workflow with explicit approvals, no production publish. Build backend digest and Android AAB from one recorded revision.
Release workflow must not authorize a build with an unapproved permission, missing data safety declaration, stale target SDK, unapproved package identifier, fake platform success, public diagnostic endpoint or undisclosed third-party SDK. A test-signed staging AAB is explicitly not production proof.
ANDROID: Distinct debug/stage/release IDs. R8 shrink and mapping protection, backup rules, no debug trust, cleartext or test bindings. Separate upload and app signing keys. Verify SDK and native libraries including 16 KB page compatibility when applicable.
BACKEND: Generate API compatibility report, migration expansion order, readiness, canary and rollback gates. Preserve previous supported client.
DATABASE: Validate previous API against expanded schema and backfill. No automatic destructive downgrade or contract migration.
API: Check OpenAPI diff, signed build DTOs, release socket TLS and redirects. Explicit protected environment credentials only.
SECURITY: Use isolated staging signing credentials or ephemeral CI test key. Never generate or export production signing identity without owner. Keep secrets out of build cache.
EDGE CASES: Key unavailable, signing mismatch, shrinker removes serializer, rollout halt and provider outage.
TESTS EXPECTED: Install bundle-generated APK set on supported emulators. Verify signature, variant hosts, SBOM scan, minified auth and challenge smoke, compatibility and rollback job denial.
DONE WHEN: Reproducible candidate and verification report. Test signature clearly distinct from production authorization. Release actions remain locked.

### S70 - Checkpoint · live staging integrations
kind: REQUIRED - CHECKPOINT
needs (direct inputs): S16, S23, S24, S47, S49, S65, S67, S68, S69
feeds (used by): S71, S72, S76, S77
decisions/gates: P3 staging (OPEN until owner approves exact wording)
SCOPE / PATHS: quality/e2e/staging, ops/runbooks/staging, protected staging workflow. (+ their tests, registrations, verification scripts, records.) New dependencies — approved staging accounts and devices only. No live deployment.
BUILD: Require P3 staging authorization, approved budget, region and isolated test tenants. Exercise real integrations with synthetic data only. Do not disclose device activity or enact real restrictions.
Require only staging-specific P3 inputs here. Record budget approval, cloud and provider project identity, physical devices, staffed test receiver and exact scope of authorized sends. No policy gate is waived. Staging tests may use synthetic usage only.
ANDROID: Use physical Android devices and real staging FCM credentials. Test background, permission denial, token replacement, OEM restrictions and generic lock-screen output.
BACKEND: Validate actual TLS, SES test inbox, Firebase HTTP v1, Upstash script and Pub/Sub, S3 conditional upload and hard purge, IdP MFA and allowlist. Verify private ingress and alert delivery to authorized test sink.
DATABASE: Use staging PostgreSQL roles, transaction locks and worker restart. Confirm actual provider deletion and no backup of evidence.
API: Golden API, WSS and signed stream with real host rules. Verify web deletion and recovery redirects.
SECURITY: No real-user credentials, outside recipients, public test endpoints or production data. Validate actual access policies and scrub logs.
EDGE CASES: Delivery loss, conditional URL replay, stale token, expired lease, storage failure, missing MFA and IAM denial.
TESTS EXPECTED: Run multi-device staging scenario plus previous checkpoints. Capture redacted receipts and provider request IDs. Missing access → BLOCKED, no mocked substitute.
DONE WHEN: All required provider paths and privacy assertions demonstrated on staging, including actual FCM and private media deletion.

### S71 - Prove performance, migration safety and disaster recovery
kind: REQUIRED
needs (direct inputs): S04, S06, S63, S66, S67, S68, S69, S70
feeds (used by): S72, S76, S77
decisions/gates: none
SCOPE / PATHS: quality/performance, ops/runbooks/restore, ops/runbooks/rollback, ops/runbooks/migrations. (+ their tests, registrations, verification scripts, records.) New dependencies — k6, Android Macrobenchmark, approved disposable recovery environment. No live deployment.
BUILD: Exercise approved operating envelope, data recovery and binary rollback before capability clearance. Include a migration overlap and failed deployment drill.
ANDROID: Measure startup, main-thread stalls, frame jank, leak growth and battery with long lists, process churn and offline resync. Compare release-like baselines.
BACKEND: Measure p50/p95/p99, worker lag, connection pressure, reconnect burst, deadlocks and saturation. Prove safe shedding and graceful draining.
DATABASE: Restore encrypted PITR into isolation. Replay independent erasure journal before reads, block old outbox and invalidate sessions, reconcile provider state. Verify aggregates, RLS, FK integrity and no resurrected media. Measure RTO/RPO.
API: Run old and new supported Android clients against rollback image and expanded schema. Test one migrator and resumed backfill.
SECURITY: No live customer data, live provider side effects or production restores. Require temporary isolated credentials and tear down only named disposable resources.
EDGE CASES: Database failure during backfill, queue duplication after restore, erased principal reappears and release rollout halt.
TESTS EXPECTED: Run approved k6 workload, EXPLAIN hot paths and compare N+1 query counts. Report measured performance and actual restore timing with sanitized artifacts.
DONE WHEN: Approved budgets met and rollback verified without data loss beyond approved RPO. Any unmet budget or resurrected record blocks advancement.


---

## PHASE: Mandatory capability gates and final verification

### S72 - Gate · establish permissible peer monitoring
kind: REQUIRED - CAPABILITY GATE
needs (direct inputs): S32, S35, S36, S43, S57, S70, S71
feeds (used by): S73, S74, S77
decisions/gates: P1 review (OPEN until owner approves exact wording)
SCOPE / PATHS: docs/decisions/P1.md, SECURITY_REQUIREMENTS.md, quality/fixtures/policy, release configuration tests. (+ their tests, registrations, verification scripts, records.) New dependencies — no new runtime dependency. No live deployment.
BUILD: Obtain and evaluate P1 evidence for this exact audience. Google Play monitoring restrictions cover adult peer monitoring even with permission. No implementation of real peer transmission in this gate.
Start policy verification from https://support.google.com/googleplay/android-developer/answer/9888380 and https://support.google.com/googleplay/android-developer/answer/10144311 . Date the decision. If actual use is prohibited, record NO-GO. An owner's preference cannot override channel rules.
ANDROID: Review purpose disclosures, data types, hidden apps, last activity, revocation flow, battery behavior and manifest. No stealth collection.
BACKEND: Inventory each proposed destination, recipient, time granularity, derived signal and processing purpose including ranking and intervention alerts.
DATABASE: Document per-field retention, RLS, processor and deletion path. No real usage rows.
API: Keep sensitive endpoints absent until the next step. Demonstrate disabled release paths.
SECURITY: Require current written distribution-policy and qualified privacy review of actual use, plus owner approval. No sideload workaround, false parental/enterprise claim, remote enablement or generic consent waiver.
EDGE CASES: Partial clearance, policy change, unsupported geography, missing evidence or evidence for another audience.
TESTS EXPECTED: Run negative network and build checks. Record requirement, source, reviewer, scope, conditions and expiry. With current unresolved evidence, mark BLOCKED.
DONE WHEN: Only a documented permissible route covering the full mandatory original scope allows PASS. Otherwise stop here and keep launch blocked.

### S73 - Connect approved activity and accountability paths
kind: REQUIRED
needs (direct inputs): S35, S36, S37, S38, S41, S57, S72
feeds (used by): S74, S75, S76, S77
decisions/gates: P1 (OPEN until owner approves exact wording)
SCOPE / PATHS: backend/app/domains/usage, backend/app/domains/interventions, android/app/src/main/kotlin/<namespace>/core/usage, android/app/src/main/kotlin/<namespace>/feature/wellbeing, android/app/src/main/kotlin/<namespace>/feature/support, contracts/. (+ their tests, registrations, verification scripts, records.) New dependencies — only previously reviewed P1 adapters. No live deployment.
BUILD: Execute only after P1 passes. Connect the exact approved summary fields, last used/unlocked/active signals, visibility controls, authorized stage notifications and ranking input. Reject any permission or new provider outside clearance.
Activate approved test-proven source enrollment, withdrawal, binding and usage contracts. Inspect D08–D12 and D18. Record a signed-off map from each signal to its permitted purpose and audience. A material change to the clearance reopens P1.
ANDROID: Recheck OS access before collection and upload. Display active scope and recipient, allow immediate withdrawal, clear on revoke, mark stale and show confidence. No claim of continuous monitoring. No main-thread I/O.
BACKEND: Mount only approved /v1 routes. Re-evaluate every query at source and dispatch. Bind device generation, freshness and server limits. Stop scheduled work on denial, suppress queued hints and recalculate availability.
DATABASE: Use existing scoped tables. Add deletion handlers and test role-level privacy on live adapters before collecting any approved controlled test input.
API: Activate frozen usage and intervention DTOs with documented scope, age and unknown reason. Validate release build absence of test fixtures.
SECURITY: Only approved devices, participants, recipient scopes, expiry and separate purpose grants. No uncontrolled live data. No app blocking yet.
EDGE CASES: Offline revocation pending, another helper, hidden app, stale summary, rebind, duplicate sync and provider outage.
TESTS EXPECTED: Run real permitted two-device end-to-end including revocation under load, hidden projection, usage bonus and intervention gates. Repeat privacy and previous suites.
DONE WHEN: All mandatory activity paths demonstrated within P1 limits. No leak, fabricated data, stale grant or narrowed substitute. Any missing capability blocks.

### S74 - Gate · verify real Android enforcement authority
kind: REQUIRED - CAPABILITY GATE
needs (direct inputs): S39, S40, S41, S72, S73
feeds (used by): S75, S77
decisions/gates: P2 review (OPEN until owner approves exact wording)
SCOPE / PATHS: docs/decisions/P2.md, quality/e2e/device-capability, ops/runbooks/emergency-release. (+ their tests, registrations, verification scripts, records.) New dependencies — approved capability test equipment only. No live deployment.
BUILD: Verify P2 independently before installing an enforcement adapter. Require current official evidence of supported temporary app restriction for the actual target devices and channel. Managed authority does not establish consumer eligibility.
Check https://developer.android.com/reference/android/app/admin/DevicePolicyManager and https://support.google.com/googleplay/android-developer/answer/10964491 . Privileged managed-phone actions do not establish a capability on personal phones. No technical assumption may clear this gate.
ANDROID: Inspect effective privileges and test a narrowly authorized reversible capability in an isolated approved environment only. No deceptive overlay, accessibility misuse, device-admin coercion or anti-uninstall logic.
BACKEND: Keep timeout execution disabled until tested authority, fail-safe lease expiration and immediate user override are proven.
DATABASE: No data changes beyond controlled test receipts.
API: Keep RestrictionPort unbound in production and prove unsupported requests fail closed for authorization and leave device unrestricted.
SECURITY: Review lockout recovery, protected packages, legal and policy clearance and explicit owner approval of the exact mechanism. No approval by inference.
EDGE CASES: Unprivileged phone, OS update, reboot, offline expiry, killed controller, lost permission and OEM restrictions.
TESTS EXPECTED: Document actual device/OS matrix and vendor-supported release mechanism independent of app process. Verify no indefinite restriction after loss of authority.
DONE WHEN: PASS only if a supported, policy-cleared mechanism exists for target users with tested fail-safe release. Otherwise BLOCKED. A simulated screen never qualifies.

### S75 - Integrate approved bounded app control
kind: REQUIRED
needs (direct inputs): S39, S40, S41, S43, S73, S74
feeds (used by): S76, S77
decisions/gates: P1, P2 (OPEN until owner approves exact wording)
SCOPE / PATHS: android/app/src/main/kotlin/<namespace>/core/restrictions, android/app/src/main/kotlin/<namespace>/feature/support, backend/app/domains/timeouts, backend/app/jobs/timeouts, contracts/. (+ their tests, registrations, verification scripts, records.) New dependencies — only exact P2-approved platform adapter, pin in ADR. No live deployment.
BUILD: Bind the existing lease interface to the mechanism explicitly approved in P2. No substitute. Mount real authorization, cancellation and queue endpoints. If selected, integrate the reviewed O2 voice surface.
ANDROID: Show helper, reason, remaining time and prominent local exit. Never restrict essential apps. Prove expiry survives process loss and reboot, release immediately on lost authority or unsafe state. No silent extension. No main-thread I/O.
BACKEND: Recheck server authority immediately before activation. Record requested, active, rejected, overridden and ended separately with signed session-bound short-lived lease and monotonic version. Reconcile missing acknowledgments without repeating an action.
DATABASE: Persist idempotent device acknowledgments and exact active uniqueness. Keep queue and debit invariants. Add erasure handling. No secrets in audit.
API: Activate approved timeout routes plus POST /timeouts/{id}/ack(lease_version,state). Device acknowledgment never awards points or grants authority.
SECURITY: Fail safe to unrestricted device on any uncertainty. Deny unsupported phone, expired policy or consent. No background start workaround or inaccessible exit.
EDGE CASES: Power loss, disconnected device, double helper action, withdrawn OS access, stale acknowledgment and network loss.
TESTS EXPECTED: Run authorized device matrix with supervised recovery, override, revoked grant, masked app, essential app, offline, reboot and queue races. Repeat all earlier support tests.
DONE WHEN: Full intended temporary restriction works within authorization. No selected device can remain trapped after deadline or withdrawal. No adapter or clearance → BLOCKED.

### S76 - Checkpoint · full integrated release candidate
kind: REQUIRED - CHECKPOINT
needs (direct inputs): S55, S61, S62, S66, S70, S71, S73, S75
feeds (used by): S77
decisions/gates: P1, P2, P3 (OPEN until owner approves exact wording)
SCOPE / PATHS: quality/e2e/release, ops/runbooks/candidate, protected CI. (+ their tests, registrations, verification scripts, records.) New dependencies — all approved integrations and real supported devices. No live deployment.
BUILD: Rebuild the final signed staging candidate from the current revision after both platform changes. Rerun full cross-system journeys and operational checks, including every selected option.
ANDROID: Exercise actual supported min, intermediate and current APIs, two OEM families and release-like signing. Cover TalkBack, large type, rotation, battery saver, notifications, permission loss and cold process restore.
BACKEND: Run fresh-account → circle → grant → support → recovery → goals → challenges → dispute → rankings → ritual → leave → deletion. Use concurrent users, real approved providers and rollback candidate.
DATABASE: Rehearse migrations from prior revision, crash recovery, RLS matrix, full ledger rebuild, retention, PITR and deletion after restore. Verify every required handler and empty unresolved queue.
API: Diff OpenAPI, Kotlin, push and WebSocket contracts for previous and current clients, cursor gaps and compatibility.
SECURITY: Review platform evidence still valid. Test confidential data egress, optional module absence when unselected, admin isolation and privacy disclosures against actual traffic.
EDGE CASES: Partial release, old installed client, policy withdrawal, credential rotation, exposure report and restored queue.
TESTS EXPECTED: Rerun all checkpoints on the exact candidate and repeat performance and recovery after new bindings. Produce signed or integrity-hashed result manifest per build.
DONE WHEN: All journeys and platform capabilities verified together, no outstanding blockers or missing evidence. Any code fix invalidates affected evidence and requires rerun.

### S77 - Decide production readiness without publishing
kind: REQUIRED
needs (direct inputs): S66, S69, S70, S71, S72, S73, S74, S75, S76
feeds (used by): none
decisions/gates: P1, P2, P3 (OPEN until owner approves exact wording)
SCOPE / PATHS: quality/release-evidence/, ops/runbooks/go-no-go, eight root documents. (+ their tests, registrations, verification scripts, records.) New dependencies — no new product dependency. No live deployment.
BUILD: Independently verify the complete candidate. Run final compilation, tests, security, performance, integration and readiness review. Write GO or NO-GO with evidence. This step never publishes, provisions production or migrates live data.
Report scope, owner-accepted product rules, decision IDs, feature inventory including optional status, build hashes, exact test results, unresolved limitations, rollback target, release authority and expiry. Archive a trace of every numbered prerequisite and user journey. If earlier steps are blocked, a read-only assessment can report NO-GO, never PASS. Do not change live services.
ANDROID: Verify minified AAB, actual signing lineage under owner control, supported OS/OEM matrix, current target policy, accessibility, ANR, permissions, account deletion and disclosures.
BACKEND: Verify service ownership, least privilege, security review, latency budgets, live monitoring, runbooks, processor contracts, incident response and compatible rollback.
DATABASE: Verify migration chain, safeguards, query plans, deadlock results, purge receipts, confirmed backup restore and erasure replay. Compare immutable schema and application manifests.
API: Verify current and supported prior clients, API and event contracts, idempotency, revoked access and no bypass via disabled options.
SECURITY: Require current P1, P2, P3, owner decisions, moderation and privacy readiness, no unresolved critical/high defect or sensitive known bypass. Staff access and secrets rotation tested.
EDGE CASES: Missing device, expired approval, changed commit, flaky test, unsupported channel or incomplete rollback evidence → NO-GO.
TESTS EXPECTED: Actually rerun full CI, real-provider staging suite, device matrix, performance and security regression. Recheck all hash-bound evidence, licenses, user-visible declarations and release checklist. Never infer success.
DONE WHEN: GO only on complete evidence for the exact revision and mandatory capabilities. Otherwise report NO-GO and first corrective step. Even GO requires separate human deployment authorization.
