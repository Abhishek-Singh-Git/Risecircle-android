# Verification strategy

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

For persistent isolated local development supply distinct random POSTGRES_PASSWORD, DB_MIGRATOR_PASSWORD, DB_API_PASSWORD, DB_WORKER_PASSWORD and DB_RESTRICTED_ADMIN_PASSWORD through a private development shell. Keep them stable for the named volume. From root run `docker compose -f ops/compose/compose.yaml up -d --wait`. Bootstrap runs only on first initialization. In a separate migration shell with APP_ENV=local and only DB_MIGRATOR_PASSWORD, run `uv run --locked alembic upgrade head` then `uv run --locked alembic check` from backend. Defaults are 127.0.0.1 port 55432. Run the service separately with only its API credentials. Stop with `docker compose -f ops/compose/compose.yaml down` retaining the volume.

## S05 verification

Register tests/security/test_actor.py (two cases). The disposable database suite invokes tests/security/isolation.py before shutdown. Exercise real roles, catalog drift, transaction-local settings on one reused backend, simultaneous replay, changed input, revocation, deferred commit failure and audit restrictions. The S04 wheelhouse remains valid. Fresh Compose and test bootstrap create rise_purge. An existing S04 volume needs an operator to provision the isolated NOLOGIN role before upgrading. Never reset a volume to install roles. See [S05 evidence](quality/evidence/S05.txt).

## S06 verification

The required tests/jobs/test_registry.py suite checks domain coverage, required deletion, retention, authorization, moderation and job declarations, pending obligations, event shape and retry bounds. The registered PostgreSQL suite calls tests/jobs/delivery.py inside the disposable database. It exercises rollback, overdue scheduling, concurrent claims, worker termination after a file write, expiry, stale fencing, effect rollback, receipts, poison retries, audited redrive, revocation and permissions. It requires Docker Linux containers. The file is a real local external effect. No provider delivery is certified. See [evidence](quality/evidence/S06.txt).
