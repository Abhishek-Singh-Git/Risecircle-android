# Verification strategy

## 2026-12-14 | Owner verification on Windows

Owner-run Android debug compile and JVM unit tests PASS (2m 9s). First full Android debug compile and unit run since S13. PO-08 kept Gradle outside the sandbox. The gap in owner runs allowed type drift to go undetected. Record the local result before marking Android verification complete.

```powershell
.\android\gradlew.bat -p android --no-daemon --console=plain :app:compileDebugKotlin :app:testDebugUnitTest
```

`compileDebugKotlin`, `kspDebugKotlin`, `hiltJavaCompileDebug`, `compileDebugUnitTestKotlin` and `testDebugUnitTest` passed. `ChallengesViewModelTest` checks authenticated reload and deadline rejection. `ProofViewModelTest` checks transient byte cleanup and consumed-proof rejection after recreation. S61 still needs the owner-run instrumented emulator drill. Live FCM delivery remains a staging gate.

## PLANNED (from PRD)

`01_PRD_NOTES.md` Parts 2 and 7 and `02_STEP_DIGESTS.md` require real PostgreSQL and Redis, Kotlin decoding and MockWebServer, emulator and physical devices, S3-compatible fixtures, authorized staging providers, Schemathesis, k6, Maestro, Macrobenchmark, recovery drills and signed release evidence. No execution is implied by a command or scenario below.

## OBSERVED IN REPO

### Suites and existing evidence

Paths in the first column are under `backend/tests/` unless otherwise stated. Python suites use pytest with pytest-asyncio where applicable. S01–S09 rows are PRESENT_WITH_RECORDED_EVIDENCE. Earlier counts describe different revisions and must not be added together.

| Step and location | Coverage | Prior evidence |
| --- | --- | --- |
| S01 smoke/test_configuration.py, unit/test_environment.py, security/test_denials.py | Configuration and invalid inputs | `quality/evidence/S01.txt`, two 25-test clean runs |
| S02 `android/app/src/test/` and `android/app/src/androidTest/`, `quality/test_instrumentation.py` | JUnit, Turbine, Compose and Android instrumentation, lifecycle, retention and host parser | `quality/evidence/S02.txt`, 4 JVM and 7 API 37 tests plus process restoration |
| S03 contracts/test_http.py and contracts/test_wire.py | HTTPX and Uvicorn ingress, cancellation, malformed input, redaction, cursor and contract bytes | `quality/evidence/S03.txt`, 53 backend tests total |
| S04 integration/db/test_database.py | Testcontainers PostgreSQL, Alembic, roles, pool and outage | `quality/evidence/S04.txt`, 54 backend tests total |
| S05 security/test_actor.py and security/isolation.py | Context, HMAC, RLS, replay and rollback. Database suite calls isolation helper. | `quality/evidence/S05.txt`, 56 backend tests total |
| S06 jobs/test_registry.py and jobs/delivery.py | Declarations, leases, crash, retries, receipts and revocation. Database suite calls delivery helper. | `quality/evidence/S06.txt`, 58 backend, 3 parser, 4 JVM and 7 device tests plus restoration |
| S07 unit/test_limits.py, integration/limits/{test_redis,harness,safety}.py and integration/db/test_database.py | Client settings, proxies, two replicas, expiry and withdrawal | `quality/evidence/S07.txt`, owner-run Windows verification includes 67 backend tests, both live cases, 3 parser tests, 4 JVM tests and 7 device tests. |
| S08 `android/app/src/test/.../TransportTest.kt` and `android/app/src/androidTest/.../StorageTest.kt` | Typed transport, Keystore AES-GCM, Room v1→v2 migration, generation isolation and WorkManager recovery | `quality/evidence/S08.txt`, owner-run Windows Android gate: 12 JVM, 12 API 37 tests, 3 parser tests and separate-PID queue recovery. |
| S09 `quality/e2e/foundation/test_foundation.py`, `TransportTest.kt`, `FoundationTest.kt` | Schemathesis contract fuzzing, shipping-route isolation, migration matrix, dual TLS ASGI drop/replay, racing schedulers, worker crash/restart, Redis outage fallback, and emulator E2E | `quality/evidence/S09.txt`, owner-confirmed Windows verification (`android\build\s09-verification.log`, all checks passed). |
| S10 `domains/test_identity.py`, `integration/identity/test_identity_live.py` | Email normalization, Argon2id/OTP/zone/password bounds, double verification, lockout, expiry/resend, stale generation, worker retry + Mailpit delivery, purge retention, and pre-auth role isolation | `quality/evidence/S10.txt`, `.\.venv\Scripts\python.exe scripts/verify --backend-only` (`73 backend tests in 12 required suites`, `3 foundation e2e tests`, `3 instrumentation parser tests`, Ruff, mypy strict). |
| S11 `domains/test_sessions.py`, `integration/sessions/test_sessions_live.py` | Adversarial JWT claims, key overlap, fail-closed `prod` config, refresh digest, login failure throttling, concurrent parallel refresh, stolen token reuse revocation, logout/logout-all + outbox invalidation, terminated account, and cross-account RLS | `quality/evidence/S11.txt`, `.\.venv\Scripts\python.exe scripts/verify --backend-only` (`77 backend tests in 14 required suites`, `3 foundation e2e tests`, `3 instrumentation parser tests`, Ruff, mypy strict). |
| S12 `domains/test_recovery.py`, `integration/recovery/test_recovery_live.py` | Reset grant digests, DTO bounds, generic missing/pending responses, identical 5-failure throttles, Mailpit reset OTP delivery, wrong-purpose rejection, concurrent confirm race, duplicate confirm denial, full session revocation, and deleted-between-steps denial | `quality/evidence/S12.txt`, `.\.venv\Scripts\python.exe scripts/verify --backend-only` (`80 backend tests in 16 required suites`, `3 foundation e2e tests`, `3 instrumentation parser tests`, Ruff, mypy strict). |
| S13 `android/app/src/test/.../AuthSessionTest.kt`, `android/app/src/androidTest/.../AuthUiTest.kt` | 10 concurrent 401s single-flight refresh, lost refresh response, offline logout, contract decode, and Compose sign-in/signup/recovery navigation | `quality/evidence/S13.txt`, owner-confirmed `.\scripts\verify-s02.ps1` (`80 backend`, `18 JVM`, `15 API 37 emulator` tests). |
| S15 `domains/test_profile_time.py`, `integration/profile/test_profile_live.py` | Civil time (Kolkata/New York/Pacific-Apia DST, skipped/repeated boundaries, 24h elapsed edit deadline), scheduled zone changes, travel gap/overlap freeze, `PATCH /v1/me` idempotency + version conflict, worker `boundary.day.process`, and RLS isolation | `quality/evidence/S15.txt`, `.\.venv\Scripts\python.exe scripts/verify --backend-only` (`85 backend tests in 19 required suites`, `3 foundation e2e`, `1 auth e2e`, `3 parser tests`, Ruff, mypy strict). |
| S16 `security/admin/test_admin_isolation.py` | Separate admin ASGI vs public 404, mobile Bearer rejection, trusted proxy allowlist, OIDC PKCE + mandatory MFA + audience/IdP-unavailable checks, `HttpOnly` cookie + CSP + HTML XSS escaping, assignment-scoped case access + CSRF, idle/revoked expiry, and append-only `admin.case_access_audits` + `restricted_admin`/`api` role isolation | `quality/evidence/S16.txt`, `.\.venv\Scripts\python.exe scripts/verify --backend-only` (`87 backend tests in 20 required suites`, `3 foundation e2e`, `1 auth e2e`, `3 parser tests`, Ruff, mypy strict). |
| S17 `domains/test_safety.py`, `integration/safety/test_safety_live.py` | Fail-closed UGC/target registries, invisible target 404, `POST /v1/reports` idempotency + no proof copy, self-block 422, idempotent block/unblock, bidirectional block + terms gate + cleanup hook + outbox drain, and private `/admin/cases/safety` assigned-only queue without reporter disclosure | `quality/evidence/S17.txt`, `.\.venv\Scripts\python.exe scripts/verify --backend-only` (`90 backend tests in 22 required suites`, `3 foundation e2e`, `1 auth e2e`, `3 parser tests`, Ruff, mypy strict). |
| S18 `domains/test_circles.py`, `integration/circles/test_circles_live.py` | NFKC + casefold normalization, capacity/secret bounds, duplicate normalized name 409, generic 401 on missing/wrong secret, pending-no-read 404, withdraw 204, 5/actor join throttle 429, leader-only secret rotation cancelling open requests, blocked join denial, circle report resolver, and `FORCE RLS` | `quality/evidence/S18.txt`, `.\.venv\Scripts\python.exe scripts/verify --backend-only` (`93 backend tests in 24 required suites`, `3 foundation e2e`, `1 auth e2e`, `3 parser tests`, Ruff, mypy strict). |
| S19 `integration/circles/test_membership_live.py` | Non-leader denials, concurrent dual approval for last slot (`200` + `409`), DB capacity guard trigger, owner leave `409`, successor-only transfer acceptance, removal cancelling pending offer & revoking next access, repeated disband `409`, worker cleanup hook drain, and `FORCE RLS` | `quality/evidence/S19.txt`, `.\.venv\Scripts\python.exe scripts/verify --backend-only` (`94 backend tests in 25 required suites`, `3 foundation e2e`, `1 auth e2e`, `3 parser tests`, Ruff, mypy strict). |
| S20 `android/app/src/test/.../CirclesWireTest.kt`, `android/app/src/androidTest/.../CirclesUiTest.kt` | Circles & safety wire DTO contract decode, `CirclesHubScreen` & safety action Compose UI | `quality/evidence/S20.txt` (PARTIAL: `scripts/verify --backend-only` passed; Android Gradle/emulator verification pending owner Windows run per `PO-08`). |
| S21 `security/circles/test_role_isolation_matrix.py`, `quality/e2e/circles/test_roles_capacity_checkpoint.py` | Overlapping circles role/attribute matrix, extra-field 422, ID-swap 403, pooled actor-change `FORCE RLS`, dual ASGI 3-round last-slot races, and disband-during-pending race | `quality/evidence/S21.txt` (PARTIAL: Ruff, mypy strict, and both S21 suites passed; Android/emulator verification pending owner run per `PO-08`). |
| S22 `integration/notifications/test_notifications_live.py` | Quiet-hours 22:00–08:00 local time boundaries, default push-off prefs, preference persistence, two-worker idempotent event-to-inbox deduplication, owner-only read/mark-read, block suppression at read time, and `FORCE RLS` | `quality/evidence/S22.txt` (Ruff 160 files, mypy strict 159 files, `test_notifications_live.py`, `test_wire.py`, `test_registry.py` passed). |

### Commands from repository records

S01–09 entry points in `scripts/verify`, `scripts/verify-s02.ps1`, `scripts/verify-s08.ps1`, `scripts/verify-s09.ps1`, `.github/workflows/checks.yml`, `quality/evidence/S07.txt`, `quality/evidence/S08.txt`, and `quality/evidence/S09.txt`:

```powershell
python scripts/verify
.\.venv\Scripts\python.exe scripts/verify --backend-only
.\scripts\verify-s02.ps1 -JdkHome "$HOME\Documents\Codex\2026-09-27\re\work\android-tools\jdk\jdk-17.0.20.1+1" -Wheelhouse "$env:TEMP\rise-s07-wheels"
.\scripts\verify-s08.ps1
.\scripts\verify-s09.ps1 -JdkHome "$HOME\Documents\Codex\2026-09-27\re\work\android-tools\jdk\jdk-17.0.20.1+1"
```

S02 `scripts/android_verify.py` names `:app:lintDebug`, `:app:assembleDebug`, `:app:testDebugUnitTest` and `:app:assembleDebugAndroidTest`. S01–07 `AGENTS.md` reserves Android verification for the owner and defers hosted checks.

### Checkpoint comparison

All scenarios below are NOT_STARTED as integrated checkpoints. Planned scenarios follow Part 7. The observation column compares `quality/`, `backend/tests/`, `android/app/src/androidTest/`, `ops/` and `scripts/verify`. No later checkpoint artifact was identified in `quality/evidence/`.

| Step | PLANNED (from PRD) | OBSERVED IN REPO |
| --- | --- | --- |
| S09 | Real emulator, two ASGI instances, one DB, two workers. Drop response after commit and retry with same key. One row, one durable effect, interoperable envelope, no RLS carryover. | PRESENT_WITH_RECORDED_EVIDENCE: `quality/e2e/foundation/test_foundation.py`, `FoundationTest.kt`, `emulator_session.py`, `scripts/verify-s09.ps1`; owner-confirmed Windows verification in `quality/evidence/S09.txt`. |
| S14 | Two devices rotate, replay, reset and sign out. Try expired, wrong-audience and invalid-session tokens. One successor, reuse invalidation, no credential leak or protected back-stack access. | PRESENT_WITH_RECORDED_EVIDENCE: `backend/tests/security/auth/test_auth_security_matrix.py`, `quality/e2e/auth/test_auth_checkpoint.py`, `AuthCheckpointTest.kt`, and `maestro_auth_flow.yaml`; owner-confirmed PASS in `quality/evidence/S14.txt`. |
| S21 | Leader has one slot. Approve two pending requests simultaneously. Remove a member. One admission, other conflict. No visibility through an old request or new pooled connection. | No corresponding suite identified. |
| S26 | Kill worker after send, drop Pub/Sub, deny notifications and reconnect a former member. Live members converge by REST. Others cannot read message or tombstone payloads. | Crash coverage in backend/tests/jobs/delivery.py only. No recipient or socket journey. |
| S31 | Add a log offline, cross midnight, edit at 24 h, travel and replay schedule. Date correction is explicit. History, feed, checklist and streak agree. | No corresponding suite identified. |
| S43 | Five helpers, two circles and test-only usage. Revoke mid-queue and dismiss locally. Caps, denial and override survive retries. No real peer data leaves the isolated build. | No corresponding suite identified. |
| S55 | Validated proof enters review at 10:05 UTC, section sweep runs at 12:00 UTC, review deadline at 22:05 UTC. Sweep preserves the review. A 22:05 vote loses to unanswered timeout under the proposed boundary. Only one result and no archived proof. | No corresponding suite identified. |
| S61 | Apply the signed-off formula to wins, late appeals, missing usage, pair ties and duplicate jobs. Ledger, weekly ranking and an independently written oracle agree across revisions. | Backend invariants and competition checkpoint passed. Instrumented emulator drill pending (quality/evidence/S61.txt). |
| S66 | Delete a multi-role user after transfer with a pending proof upload and old token. Current access ends, affected projections update, receipt waits for purge and the exact tombstone appears. | No corresponding suite identified. |
| S70–71 | Real staging providers, isolated signed candidate, multi-device delivery, load, PITR, rollback. Recorded provider outcomes, measured objectives, restored erasure barrier and working previous image. | No corresponding suite identified. |
| S72–75 | Check current distribution rules, evidence, actual device authority and supervised failure tests. Both gates pass with genuine evidence or launch stays blocked. One capability cannot clear the other. | No corresponding suite identified. |
| S76–77 | Rebuild from locked inputs. Run integrated journeys again on the final candidate. One release manifest ties every required test and approval to the exact revision. | No corresponding suite identified. |

---

## Historical implementation records

## Owner execution rule from S03 onward

Do not invoke Gradle, Android builds or the full Android-inclusive verifier in the assistant sandbox. Gradle encounters AccessDeniedException there. Run applicable backend and contract checks independently. Supply the owner with the exact local PowerShell command for each full run, including the current JDK and wheelhouse. Check the returned results before acceptance. Owner direction from 13 December 2026: work locally only. Use scripts/verify locally. GitHub Actions and hosted checks are deferred by owner choice. Do not use remotes, branches, pushes or pull requests. The [S03 evidence](quality/evidence/S03.txt) records the successful owner run and command.

## S01 tools bootstrap

Use Git, CPython **3.12.16** and the pinned uv **0.13.15** on Windows AMD64 or glibc Linux x86-64. The Windows runs are evidenced in [S01.txt](quality/evidence/S01.txt). The owner confirmed the S01 Ubuntu job passed. The S01 evidence predates Android.

From the repository root, use the pinned interpreter to create a tools environment. On PowerShell run the following.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -I -m pip --isolated install --only-binary=:all: --no-deps --require-hashes -r quality/uv-bootstrap.txt
.\.venv\Scripts\python.exe scripts/verify
```

On Linux use the following.

```sh
python3.12 -m venv .venv
.venv/bin/python -I -m pip --isolated install --only-binary=:all: --no-deps --require-hashes -r quality/uv-bootstrap.txt
.venv/bin/python scripts/verify
```

For offline Python installation, add `--no-index --find-links DIR` to the pip command and `--wheelhouse DIR` to verification. Supply the matching uv wheel and locked dependency wheels there. Alternatively set `VERIFY_WHEELHOUSE` for verification only. The directory and installed packages stay outside Git. Missing or modified wheels block the run.

## Required checks

Run `python scripts/verify` locally with the pinned uv bootstrap. The command validates the Python and uv pins, rejects missing and unregistered suite files, exports with `uv export --locked --offline`, creates a fresh environment, runs binary-only `uv pip sync --require-hashes --strict`, then `uv pip check`, Ruff lint and format, strict mypy and each registered pytest suite. Tool output is private. Only stage labels, exit codes and counts are printed. Backend test environments are discarded. Android build outputs and the local summary are ignored by Git.

| Required suite under `backend/tests/` | Cases | Evidence |
| --- | ---: | --- |
| `smoke/test_configuration.py` | 1 | Actual environment reader, four modes, eight invalid names and missing production secret |
| `unit/test_environment.py` | 6 | Mode separation, immutable result, missing configuration, fresh reads |
| `security/test_denials.py` | 18 | Fifteen missing or invalid production secrets, two exception redactions and one display/log check |
| `contracts/test_http.py` | 24 | HTTPX, two real Uvicorn loopback listeners, lifecycle, ingress, malformed JSON, denial, size, logging and cancellation |
| `contracts/test_wire.py` | 4 | Contract regeneration, page bounds, versions and cursor integrity |

Register each added `test_*.py` in `SUITES` in `scripts/verify`. A skipped, empty or failing suite cannot satisfy the step. Diagnose locally from `backend/` using `uv run --locked pytest -q tests/smoke/test_configuration.py`, `uv run --locked ruff check app tests ../scripts/verify` or `uv run --locked mypy app tests ../scripts/verify` with the pinned tools and registry access. Never print environment values.

## Historical S01 clean and negative runs

1. Use two independent `git clone --no-local` checkouts at the recorded revision. Check `git status --porcelain` before and after, install the bootstrap afresh in each and run the shared command. Both runs need 25 passes, with no skipped tests.
2. In a third disposable checkout invert the smoke assertion from `is Environment(mode)` to `is not Environment(mode)`. Require pytest failure and a nonzero runner exit. Restore the original file.
3. Separately remove the smoke file, mark the test skipped, change the pytest pin without relocking and corrupt its wheel hash. Restore the original bytes after each attempt. Expect a nonzero exit every time. Re-run the full clean command and verify a clean Git status.

[Implementation status](IMPLEMENTATION_STATUS.md) records actual results and outstanding evidence. No mock substitutes for an applicable live integration.

## Planned matrix

Each introduced module must add its own required suite to the runner, register evidence and keep earlier regressions running. Missing required evidence blocks that step. Use synthetic fixtures for unit tests and independent real systems for integration claims. No mock can close a live gate.

| Module or boundary | Required evidence when introduced |
| --- | --- |
| Repository and settings | Clean install twice, lint, types, valid and invalid environments, redaction, fail-closed suite discovery and CI parity |
| Android core, features and navigation | Gradle build and lint, JVM state and repository tests, Android emulator recreation, process death, offline retry, accessibility and navigation, physical device compatibility |
| FastAPI and contracts | Real ASGI integration, schema diff, strict DTOs, errors, auth denials, idempotency, old-client and Kotlin/Python fixture compatibility |
| Identity, circles, goals and consent | Membership races, server actor, cross-account denial, grant withdrawal, timezones and duplicate handling |
| PostgreSQL, Alembic and repositories | Real PostgreSQL 17, fresh and populated upgrade, one head, drift, downgrade/re-upgrade or restore, forced RLS and role isolation |
| Workers, outbox and Redis | Real database and Redis integration, concurrent workers, lost lease, crash recovery, duplicate jobs and admission outage |
| Chat, push and partner support | Native socket delivery after commit, REST repair, replay, reauthorization, notification privacy and provider checks |
| Wellbeing and device control | Consent policy, private recovery, unknown data, real-device revocation, recovery and distribution evidence for P1/P2 |
| Challenges, evidence and appeals | Log eligibility, private storage, one-view and purge integration, 12-hour review and independent cleanup boundaries, no proof in appeals |
| Rankings, partners and rituals | Score limits, late revisions, roster concurrency, rotation without implicit grants and timing tests |
| Admin, security and operations | Workforce OIDC, anti-abuse, redaction, least privilege, real provider compatibility, backup restore with erasure replay and release policy review |

Electives require their own checks if selected. No future test command or gate has passed by virtue of this plan.

## S02 current verification

The [accepted run](quality/evidence/S02.txt) passed 25 backend, 3 parser, 4 JVM and 7 emulator tests plus the independent process-kill check. The owner accepted the Windows result. Hosted Ubuntu verification must be recorded separately when available.

From the repository root with the S01 tools environment, run the following in PowerShell. Pass the installed Temurin JDK 17 directory. Use the wheelhouse flag only for a directory containing the locked Python wheels.

```powershell
.\scripts\verify-s02.ps1 -JdkHome $env:JAVA_HOME -Wheelhouse "$HOME\Downloads"
```

The helper sets SDK and Java variables for the command and restores them on exit. It writes a redacted summary to `android/build/s02-verification.log`. Gradle still needs access to its distribution, the plugin portal, Google Maven and Maven Central on first use. On Linux set JAVA_HOME and ANDROID_HOME and run `python scripts/verify`. The hosted workflow uses that command too.

Require Android 17 platform 37.0, Build Tools 36.0.0, platform-tools, command-line tools, hardware acceleration, emulator and the `system-images;android-37.0;google_apis_playstore;x86_64` image. Keep emulator port 5582 free. The verifier creates its own temporary Pixel 8 and cleans it up. No personal device or existing AVD is required.

| Gate | Required evidence |
| --- | --- |
| Regression | 25 Python tests, lint, formatting, strict types and unchanged public boundaries |
| Build | Wrapper checksum, clean debug lint, both APKs, four passing JVM XML cases and APK permission inspection |
| JVM | One start per key, redacted error and retry, cancellation, bounded saved draft |
| Seven device tests | Activity recreation, rotation, back stack and retry, keyed observer disposal, large font and accessibility semantics, StrictMode interaction check, destroyed activity release with LeakCanary and weak reference |
| External process test | Type a synthetic draft, background the app, request an OS kill, observe the old PID disappear, relaunch the task, confirm a different PID and restored draft |

Run the full command after dependency or source changes. The accepted revision 3 test APK was rebuilt with Espresso Core 3.7.0. The previous build used a Compose test dependency on 3.5.0. If a test fails, check the redacted exception, nested cause and library frame when present. Do not post raw traces or device data.

For unchanged Android sources, build inputs and existing debug APKs, use this diagnostic shortcut from the repository root. It rejects test APKs older than the app build script or catalog. This timestamp check cannot detect every stale build.

```powershell
.\scripts\verify-s02.ps1 -DeviceOnly -JdkHome $env:JAVA_HOME
```

Supply the JDK 17 folder explicitly if JAVA_HOME is unset. This writes a separate redacted `android/build/s02-device.log`. It skips the build and cannot confer S02 PASS. The full verifier also runs three host parser tests. Each registered device case must start and succeed exactly once. The runner must finish with Android result code -1. A skipped test, crash, incomplete result or duplicate fails even if the formatted summary looks green.

The activity recreation test is distinct from the host-driven process kill. Do not substitute force-stop, saved-state construction or rotation for that test. API 29 and intermediate-device coverage remain separate compatibility work. The current CI job targets API 37.

For private build diagnostics run this in a shell with JDK 17 and the SDK configured. Avoid sharing raw logs containing credentials or paths.

```powershell
.\android\gradlew.bat -p android --no-daemon --console=plain clean :app:lintDebug :app:assembleDebug :app:testDebugUnitTest :app:assembleDebugAndroidTest
```

Review `android/app/build/reports/lint-results-debug.html` and `android/app/build/test-results/testDebugUnitTest/` when generated. Run the full entry point again after any fix. A missing result, skipped suite or failed build blocks S02. Record a successful hosted run separately.

## S03 reproducibility

From the root run `.\.venv\Scripts\python.exe scripts/verify` or the existing PowerShell wrapper with the S03 wheelhouse. The wrapper name still references S02 because it also configures Java and the Android SDK. The old S01 wheels alone are insufficient. The verifier explicitly loads the pinned asyncio plugin with other pytest plugin autoload disabled.

From `backend/` run `uv run --locked pytest -q tests/contracts`. HTTPX exercises ASGI lifespan and two live ephemeral loopback listeners. Synthetic routes are built only in tests. The suite compares exact UTF-8 JSON bytes from independent factories with committed artifacts. The [negative cases](contracts/malformed.json) are inputs, never generated by the exporter.

To review an intentional change, set APP_ENV to test, run `uv run --locked python -m app.core.http.contracts` from `backend/`, then inspect `git diff -- ../contracts`. Do not regenerate in verification. To inspect private health locally with the same environment, use `uv run --locked uvicorn app.main:create_internal_app --factory --host 127.0.0.1 --port 8100 --no-access-log --no-proxy-headers` and send Host localhost. No deployment is involved. Full verification and limitations are recorded in [S03 evidence](quality/evidence/S03.txt).

## S04 verification

The [owner run](quality/evidence/S04.txt) passed 54 backend tests, 3 parser tests, 4 JVM tests and 7 emulator tests. The PostgreSQL test runs independently of the persistent Compose volume.

The shared runner requires tests/integration/db/test_database.py and Docker Linux containers. Run the backend subset with the command in quality/evidence/S04.txt. The full PowerShell wrapper still includes Android. Testcontainers provisions a separate disposable rise_test with generated passwords. Only that instance undergoes downgrade, fault injection and shutdown. Never point these tests at shared data.

For persistent isolated local development supply distinct random POSTGRES_PASSWORD, DB_MIGRATOR_PASSWORD, DB_API_PASSWORD, DB_WORKER_PASSWORD, DB_RESTRICTED_ADMIN_PASSWORD and REDIS_PASSWORD (64 hex characters) through a private development shell. Keep them stable for the named volume. From root run `docker compose -f ops/compose/compose.yaml up -d --wait`. Bootstrap runs only on first initialization. In a separate migration shell with APP_ENV=local and only DB_MIGRATOR_PASSWORD, run `uv run --locked alembic upgrade head` then `uv run --locked alembic check` from backend. Defaults are 127.0.0.1 port 55432. Run the public service separately with API credentials, REDIS_PASSWORD and an independent LIMIT_HMAC_KEY. Stop with `docker compose -f ops/compose/compose.yaml down` retaining the volume.

## S05 verification

Register tests/security/test_actor.py (two cases). The disposable database suite invokes tests/security/isolation.py before shutdown. Exercise real roles, catalog drift, transaction-local settings on one reused backend, simultaneous replay, changed input, revocation, deferred commit failure and audit restrictions. The S04 wheelhouse remains valid. Fresh Compose and test bootstrap create rise_purge. An existing S04 volume needs an operator to provision the isolated NOLOGIN role before upgrading. Never reset a volume to install roles. See [S05 evidence](quality/evidence/S05.txt).

## S06 verification

The required tests/jobs/test_registry.py suite checks domain coverage, required deletion, retention, authorization, moderation and job declarations, pending obligations, event shape and retry bounds. The registered PostgreSQL suite calls tests/jobs/delivery.py inside the disposable database. It exercises rollback, overdue scheduling, concurrent claims, worker termination after a file write, expiry, stale fencing, effect rollback, receipts, poison retries, audited redrive, revocation and permissions. It requires Docker Linux containers. The file is a real local external effect. No provider delivery is certified. See [evidence](quality/evidence/S06.txt).

## S07 verification

### Revision 2 owner run from Windows Command Prompt

Start Docker Desktop with Linux containers. Expect linux from the second command. Stop if that fails. The existing PowerShell wrapper launches scripts/verify once, including both disposable integration suites and the Android checks. No persistent Compose instance or manual migration is needed.

```cmd
cd /d "%USERPROFILE%\Desktop\GrowCircle2.0\Risecircle-android"
docker info --format "{{.OSType}}"
powershell.exe -NoProfile -ExecutionPolicy Bypass -File ".\scripts\verify-s02.ps1" -JdkHome "%USERPROFILE%\Documents\Codex\2026-09-27\re\work\android-tools\jdk\jdk-17.0.20.1+1" -Wheelhouse "%TEMP%\rise-s07-wheels"
echo Verification exit code: %ERRORLEVEL%
type "android\build\s02-verification.log"
```

Return the current redacted summary and exit code. Expect 67 backend tests across 10 suites, including 8 limit unit tests and one case each in integration/db and integration/limits. Confirm the three parser tests and Android build, JVM, device and process-restoration results. If the wrapper stops before saving a new log, return the current console failure instead of a stale log.

The integration fixture supplies SAFETY_LIMIT_PER_MINUTE=2 to prove a non-default capacity. The live regression observes the API waiting on the admin lock before expiry, releases it after expiry and checks a fresh window with one hit. A separate over-budget wait must return 503. Only use disposable containers. An existing database stamped with the earlier s07_001 will not rerun edited migration code.

### Other verification entry points

The S07 Windows wheelhouse adds redis-8.2.0-py3-none-any.whl to the S04 wheels. The lock verifies its SHA-256. With Linux containers available in Docker Desktop, run from the project root in PowerShell.

```powershell
.\.venv\Scripts\python.exe scripts/verify --backend-only --wheelhouse "$env:TEMP\rise-s07-wheels"
.\scripts\verify-s02.ps1 -JdkHome "$HOME\Documents\Codex\2026-09-27\re\work\android-tools\jdk\jdk-17.0.20.1+1" -Wheelhouse "$env:TEMP\rise-s07-wheels"
```

For an online clean install omit the wheelhouse option. The full wrapper writes android/build/s02-verification.log. Only accept a log containing both the new limits suite and the database suite. A previous 58-test backend summary predates S07.

The unit suite checks trusted hops, HMAC separation, malformed settings, TLS policy, closed sockets, cancellation and header filtering. The Redis suite requires a disposable redis:7.4.12-bookworm and checks the server version, concurrent HTTP requests across two app factories, a replacement instance, atomic target rejection, retry rounding, expiry, spoofing and server shutdown. The PostgreSQL suite also starts Redis and stops it before checking owner-only withdrawal, anonymous and cross-actor denials, contention, expiry, cleanup and grants. It rehearses fresh installation, a populated S06 outbox, downgrade and re-upgrade, and Alembic drift. Never interrupt a shared service.

For Compose use the S04 settings plus a random 64-hex REDIS_PASSWORD. Redis listens locally on 127.0.0.1 port 56379 with persistence disabled. Run `docker compose -f ops/compose/compose.yaml config --quiet` without printing expanded secrets. [Evidence and diagnostics](quality/evidence/S07.txt) distinguish static checks from live gates.

## S08 focused owner gate

[Owner evidence](quality/evidence/S08.txt) records 12 JVM and 12 distinct API 37 emulator tests plus separate process checks.

From the repository root in Windows CMD with the existing Android SDK, JDK and Python bootstrap:

```cmd
powershell.exe -NoProfile -ExecutionPolicy Bypass -File ".\scripts\verify-s08.ps1"
```

This initial run needs repository access. It generates the app lock and transitive verification metadata when the lock is absent. Review new hashes and keep the generated lock, XML and Room export. Never regenerate to silence a mismatch. The script calls `scripts/verify --android-only` for one clean Android gate. The normal verifier still includes backend checks. S08 changes no backend behavior and needs no Docker.

Require strict dependency verification, stable lock and schema bytes, clean lint and debug APK checks, all 12 JVM and 12 instrumentation methods, then queuedIntentAcrossProcesses under a different PID and the existing background process restoration. The first process stores synthetic data. The second checks generation isolation, decryption and cleanup. StorageTest includes populated migration, key loss, concurrent unique work, switch isolation, preferences and a saved-bundle scan. ShellTest retains the rotation and accessibility checks. Use a connected disposable emulator for the constrained worker.

Capture the three SHA256 lines and the current invocation's summary at `%TEMP%\rise-s08-verification.log`. If bootstrap fails before creating the summary, capture the first failing task and sanitized error. See [S08 results](quality/evidence/S08.txt).

## S09 checkpoint owner verification

Requires Docker Desktop running Linux containers, Temurin JDK 17, Android SDK 37 (`platforms;android-37.0`, `build-tools;36.0.0`, `platform-tools`, `emulator`, `system-images;android-37.0;google_apis_playstore;x86_64`), OpenSSL (in `PATH` or Git for Windows), and bootstrapped `.venv`. From the repository root in PowerShell:

```powershell
docker info --format "{{.OSType}}"
.\scripts\verify-s09.ps1 -JdkHome "$HOME\Documents\Codex\2026-09-27\re\work\android-tools\jdk\jdk-17.0.20.1+1"
```

Return the exit code and `android\build\s09-verification.log`. Expect `67` backend tests in 10 required suites, `3` foundation E2E tests, `3` parser tests, clean Android lint and debug APKs, `14` JVM unit tests, `14` API 37 emulator tests (including `FoundationTest`), emulator Redis outage fallback + worker restart pass, separate-PID `queuedIntentAcrossProcesses` reopen, host PostgreSQL single-effect/receipt/audit/RLS verification, and `process_restore()`. See [S09 evidence](quality/evidence/S09.txt).
