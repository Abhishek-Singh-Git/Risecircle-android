# Implementation ledger

## S01 - revision 3 - PASS

Prerequisites — no previous step. GitHub showed an empty repository. No prior tests, conflicting architecture, working code or repository instructions existed. Git 2.55.0.windows.3, CPython 3.12.16 and uv 0.13.15 were available for this work. A dependency probe installed all 13 Windows distributions and passed `uv pip check`.

Approval — the owner's S01 instruction authorizes the foundation only. No D01–D22 or C1–C5 decision was used or approved. O1–O5 remain individually unselected. P1 and P2 are unresolved launch gates. P3 is deferred until operator action is required.

### Before edits

| Concern | S01 boundary |
| --- | --- |
| Owner and visibility | Repository tooling and backend core. Developers and CI receive check results. No user-facing actor or API exists. Keep credentials and settings private. |
| Recreation and process loss | Reread the environment on every load. Rebuild a disposable verification environment after interruption. Android recreation is inapplicable before the client exists. |
| Constraints and transaction | Exact environment allowlist and no default production secret. No database or business transaction. |
| Offline and duplicate runs | Use the locked, hash-checked packages. Missing artifacts must fail. Repeat runs must leave tracked inputs unchanged. |
| Partial failure | Return nonzero, discard temporary state, correct the input, then repeat from a clean checkout. No remote effects to compensate. |
| Objective evidence | Locked installations, lint, strict types, smoke and denial suites twice, forced smoke failure and restoration, missing suite failure, CI review. |

### Work and verification · 12 December 2026

The original folder contained only the PRD and S01 instructions. GitHub showed an empty repository. Created an isolated local `main` with the supplied origin. No remote write was made. The owner charter in `b403aad` predates code in `eef3a76`. The verified implementation revision is `6233db2750023658f9f1e40b671352e092e95dae`. The following records-only change adds evidence without changing tested code.

- Added the eight root records, `.gitattributes`, `.gitignore`, `.python-version`, `quality/uv-bootstrap.txt`, `backend/pyproject.toml`, `backend/uv.lock` and empty reservations in `android/`, `contracts/`, `ops/` and `docs/decisions/`.
- Added `backend/app/core/config.py`, three required suites under `backend/tests/`, `quality/fixtures/environment.json`, executable `scripts/verify` and `.github/workflows/checks.yml`.
- No prior interface or regression suite existed. Public API, schema and migration deltas are empty. No app, service, secret, remote credential or deployment was added.

#### PASS · local and workflow configuration

[Recorded commands, exit results and counts](quality/evidence/S01.txt) cover the corrected revision. [Reproduction instructions](TESTING_STRATEGY.md) include setup and negative tests. Windows package installation used real PyPI wheels from an external directory because the shell could not connect to PyPI. Generated the dependency graph with uv, replaced machine-specific sources with verified PyPI URLs, hashes and sizes, and verified the portable lock offline. The system Python and uv were left unchanged.

| Check | Result |
| --- | --- |
| `uv lock --check --offline`, hash and platform review | 17 wheel files verified. 13 Windows packages installed. 12 Linux packages resolved by dry run only. |
| Two `git clone --no-local` checkouts and the workflow's `python scripts/verify` with `VERIFY_WHEELHOUSE` | 25/25 in each, comprising 1 smoke, 6 unit and 18 security tests. Both fresh bootstraps, locked installs, dependency checks, lint, format and strict types passed. Both checkouts stayed clean. |
| Third checkout with injected failures | Inverted assertion, missing smoke file, skipped test, stale project pin and corrupted wheel hash each returned 1. Files restored byte-for-byte. 25/25 passed again. |
| Targeted pytest, Ruff and mypy | Smoke 1/1, unit and security 24/24, lint clean, format and types clean on 5 files. |
| Security and CI review | 16 Git ignore probes passed, no test canary in output. Parsed the workflow, checked both action SHAs, permissions, triggers, credential handling and executed its actual verification command locally. |

#### FAIL · resolved during implementation

The initial Windows-only artifact directory could not resolve Linux. Added verified Linux wheels to the temporary input. Fixed lint, disabled shared uv cache use, retained platform variables required by the Windows resolver and preferred the bootstrap environment's uv over an older system binary. The initial clean-run harness also needed explicit interpreter selection on Windows. No known failing local check remains. Intentional denial results above are expected.

#### PASS - hosted checks

On 13 December 2026 the owner confirmed a successful green GitHub Actions run on `main` and explicitly marked S01 PASS. [Checks run 49006134971](https://github.com/Abhishek-Singh-Git/Risecircle-android/actions/runs/49006134971) corresponds to `8f7ce961e24b3691e57c8f0d411fdd201fd6ca64`. Local HEAD and origin/main agreed at S02 intake. Only records changed since the two clean checkouts. The earlier network blocker in the original transcript is historical. The acceptance basis is the owner's direct verification. No independent log download is claimed.

#### Deferrals and handoff

- P1 and P2 remain unsatisfied launch gates. Owner feasibility review is requested now. P3 remains conditional on credential, deployment, budget and operator approval. No release work happened.
- Android builds, device tests, HTTP contract diffs, live PostgreSQL/Redis, migration rehearsal, storage, restore and provider checks are inapplicable because their components do not exist. They become mandatory when introduced.
- Preserve the [owner invariants](PROJECT_CONTEXT.md), [server boundary](SECURITY_REQUIREMENTS.md) and [interfaces](API_CONTRACTS.md). S02 must preserve the root runner, register its checks and use the reserved Android root. S03 must reuse the typed environment boundary and keep secret values out of errors, logs and responses. D01–D22 and C1–C5 still require stored decisions at first use.
- Roll back with Git reverts of the S01 commits from newest through the initial charter, newest first. Preserve unrelated work and the external inputs. No database rollback or deployment reversal is needed.

**Handoff** - S01 authorized S02 only.

### Future records

For each step append its ID, revision, prerequisites, exact approvals and decision links, completed changes, compatibility and migration IDs, commands with counts and evidence paths, unresolved issues, conditional deferrals, rollback and next eligible action. Mark only verified work PASS.

## S02 - revision 3 - PASS

13 December 2026. Prerequisite S01 PASS on main at `8f7ce96`. The owner confirmed the green run and authorized lightweight public lookups, preparing the shell and tests, and local dependency download/build by the owner. The owner explicitly accepted S02 after the full local run passed. No D01-D22 or C1-C5 decision was used. No scope, launch or deployment approval was added.

### Before edits

The Android app owns UI, diagnostic state and lifecycle effects. Actor and visibility are limited to developers on a debug device. Keep the draft across recreation and OS-saved process loss, reset ephemeral state and release observers. Offline operation is local. Deduplicate effects per key and navigation owner, allow retries with a new key, cancel replaced work and expose no error details. There is no network transaction or durable model. Objective checks cover clean build, lint, JVM state tests, rotation, restoration after PID change, navigation, accessibility, StrictMode and retention.

### Source and evidence

- Gradle root, catalog, wrapper, app build, manifest, strings, five Kotlin production files and three test files under `android/`. Reserved the provisional ID `dev.risecircle.shell`. No release variant, new service, API delta, persistent schema or migration ID.
- Extended `scripts/verify` and `.github/workflows/checks.yml`. Added `scripts/android_verify.py`, `scripts/verify-s02.ps1`, updated root records and [evidence](quality/evidence/S02.txt). [Build versions](ARCHITECTURE.md) and [rerun commands](TESTING_STRATEGY.md) are recorded separately.
- **PASS** - backend 25/25, Ruff, formatting, strict mypy, wrapper generation and hash checks, Gradle version, AAPT2 resource compilation, Kotlin syntax inspection, workflow structure, test registration, SDK and temporary AVD configuration.
- **PASS** - owner Windows run via `scripts/verify-s02.ps1` supersedes the earlier sandbox build error. Clean Android lint, both APKs, selected permission checks and 4/4 JVM tests passed. Boot and both installs preceded the instrumentation failure. Revision 2 adds per-test diagnostics and a separate device-only replay. Three host parser tests with 14 subtests passed alongside the 25 backend tests.
- **Resolved failure** - the first device replay passed retention and failed six Compose cases. Revision 3 pinned instrumentation-only Espresso Core 3.7.0 for API 37 and added a stale APK guard and redacted cause reporting. Production Kotlin was unchanged by the repair.
- **PASS** - `.\scripts\verify-s02.ps1 -JdkHome <Temurin-17.0.20.1+1> -Wheelhouse "$HOME\Downloads"` completed successfully. The [accepted transcript and APK hashes](quality/evidence/S02.txt) record 25 backend, 3 parser, 4 JVM and 7 device tests. The separate background kill confirmed a new PID and restored draft. Rotation, recreation, effect cleanup, back stack, large text, accessibility semantics, StrictMode and retention passed.
- **Scope and remaining evidence** - packaged debug manifest reviewed in [security requirements](SECURITY_REQUIREMENTS.md). Hosted Ubuntu Checks has no verified S02 result yet. Physical devices and other API levels were not tested. No HTTP contract or schema changes require diffs, migrations or restore tests.
- **Rollback** - revert only the S02 shell, tests, verification and corresponding records. Retain S01 approval. No destructive data change or external rollout to reverse.

### Handoff after local acceptance

S08 must use the injected dispatcher and clock boundaries. S09 must keep the required suites and real device evidence distinct. S35 must not infer consent, usage or authority from restored UI state. S69 must preserve debug isolation, redaction and device verification. P1 and P2 remain unresolved launch gates. P3 is deferred. S03 was the next eligible action. Hosted evidence is tracked separately.

## S03 - revision 1 - PASS

13 December 2026. Clean baseline main at `48b54a5` matching origin/main. Verified S01 PASS at `8f7ce96` and owner-accepted S02 PASS from the ledger and evidence. The owner authorized S03 only, including the six pinned dependencies. No decision under D01-D22 or C1-C5 was used. No rollout or new product behavior was approved.

### Before edits

The backend owns ASGI, request validation and public contracts. Only internal probes have anonymous visibility. Public access fails closed. Process loss rebuilds the readiness registry. Android recreation is inapplicable. No business write, session, storage transaction or offline queue exists. Repeat probes are safe, cursors bind the actor and filters, and future mutations need transactional deduplication. Clean up partial startup, cancel failed sibling tasks and sanitize errors. Verify those properties through HTTPX, live listeners, negative inputs, captured logs and byte comparison.

### Implementation and evidence

- `backend/app/main.py` and `backend/app/core/http/{boundary,wire,contracts}.py` add the factories, health registry, input and log controls, version and idempotency helpers and contract exporter. The S01 parser and S02 Android code are unchanged. See [interfaces](API_CONTRACTS.md), [dependencies](ARCHITECTURE.md) and [review](SECURITY_REQUIREMENTS.md).
- `backend/pyproject.toml`, `backend/uv.lock`, `backend/tests/contracts/`, `scripts/verify`, five JSON files in `contracts/`, the eight root records and [S03 evidence](quality/evidence/S03.txt) cover pins, fixtures, checks, commands and results.
- **PASS** - locked clean Python install, consistency, Ruff lint and format, strict mypy, 53 backend tests and 3 parser tests. Both live ingress tests, failure cleanup, sanitized denials and deterministic export passed. A deliberately modified spec failed as expected.
- **Historical sandbox failure** - Gradle catalog generation stopped at AccessDeniedException on gradle-classloaders-9.3.1.jar. The offline Python retry resolved a separate registry access failure.
- **PASS** - the owner confirmed S03 after the full Windows rerun. The saved log confirms clean lint, APK assembly, permission checks, 4 JVM and 7 API 37 emulator tests. All 67 tests passed, along with a separate background kill, PID change and draft restoration check. No hosted S03 result. No public operation, schema delta, migration ID or deployment. Database upgrade, drift, rollback, restore and external service checks do not apply.
- **Rollback** - revert only S03 factories, helpers, artifacts, suites, runner registrations, dependency files and related records together. Preserve the S01 parser and S02 acceptance. No data rollback.

### S03 handoff

S04 and S05 must retain service-owned transactions, per-task sessions, bounded checks and after-commit delivery. S07 must preserve deny-by-default authorization and trusted actor binding. S08 consumes the JSON fixtures with additive response handling. S09 must keep the suites mandatory and reject contract drift. S68 must preserve private ingress, redaction and bounded failure handling. P1 and P2 remain launch gates and P3 requires separate approval. S04 is eligible next. Install PostgreSQL and a safe migration pipeline. No later step started.

## S04 - revision 1 - PASS

S01 through S03 PASS confirmed including the local S03 transcript. Baseline 48b54a5 plus uncommitted S03. Owner authorized S04 only and confirmed Docker Engine 29.7.2 linux. No stored decision required. No deployment.

Before edits the server owned request lifecycle and readiness. S04 separates database operators from runtime actors. Recreate pools on restart. No Android or offline state. Roll back partial transactions and release locks on disconnect. Retry only idempotent commands. Check actual roles, migration serialization, upgrade paths, drift, cancellation, exhaustion and readiness.

Changed files include ops/compose, backend/app/core/db, main registration, Alembic configuration and migrations, pins and lock, database integration and HTTP contract tests, scripts/verify and records. See [evidence](quality/evidence/S04.txt). One head s04_001. No public API changes. The 13 December 2026 owner run passed all 68 registered tests and separate process restoration. The saved transcript supersedes the sandbox Docker permission failure. The Testcontainers suite verified blank upgrade, drift checks, lock contention, disposable downgrade, populated re-upgrade preserving a sentinel row, runtime DDL denial, retry eligibility, pool exhaustion, rollback on cancellation and exception, connection return and readiness 503 on outage. Compose configuration passed separately. Persistent local startup and hosted CI were not demonstrated. Roll back S04 source changes separately from S03. Preserve local data and use forward repair outside disposable tests.

S05 must enforce actor isolation and row policies. S06 must retain transaction ownership and after-commit delivery. S09 requires real role and migration checks. S67 must budget connections and isolate credentials. S71 must rehearse recovery. S05 became eligible after S04 acceptance.

## S05 - revision 1 - PASS

13 December 2026. Recorded S01-S04 PASS including S03 and S04 local evidence. Base 48b54a5 plus preserved uncommitted S03/S04. Owner authorized S05 only. No product decisions, releases or new packages.

Before edits the backend owns verified actor context, service transaction and private receipts. No Android recreation or offline storage change. Process loss must roll back unfinished work. A duplicate after commit rechecks permission and resolves by unique identity. Test the database boundary with real roles, contention, forced errors and pool reuse.

Changed core/security, core/idempotency, core/audit, HTTP key validation, Alembic metadata and s05_001, bootstrap role, security and integration tests, contract test, runner and records. No public operation or Android fixture changes. [Commands and results](quality/evidence/S05.txt) record 70 passing tests in the owner run. These include 56 backend tests, including the real PostgreSQL/Testcontainers suite, 3 instrumentation parser tests, 4 JVM tests and 7 emulator tests. Background process restoration passed. Roll back only S05 source changes on an unmigrated checkout. Test rollback drops keys before events. Never discard live audit history.

S06 must bind committed events. S07 and S10-S11 must supply verified identities and revoke first. S08 preserves UUID keys across safe retries. S09 retains real role and drift checks. S16, S18, S27, S36 and S46 must reauthorize every scoped operation and replay. S06 became eligible after S05 acceptance.

## S06 - revision 1 - PASS (local)

13 December 2026. Verified S01 through S05 PASS including S04 and S05 owner transcripts on baseline 414b9d1. Owner scope S06 only. No D01-D22 or C1-C5 decisions, new packages or deployment.

Before edits the server owns scheduling, source transactions and visibility. No mobile recreation or offline storage work applies. Duplicate enqueue must preserve a single obligation. Recover process loss through leases, atomic receipts and fenced acknowledgments. External effects require their own deduplication. Test crash, rollback, contention and authorization with actual roles.

Changed backend/app/jobs, app/core/outbox, migration metadata and s06_001, job, security and integration tests, scripts/verify, the job fixture and root records. Public v1 unchanged. [Evidence and commands](quality/evidence/S06.txt) record the successful local run after the duplicate jobs constraint name was fixed. All 72 tests passed, including live PostgreSQL migration, lease, crash and replay checks. Background process restoration passed separately. The owner reported a hosted Android plugin failure. Hosted verification is deferred by choice. Roll back unmigrated S06 changes together. Preserve outstanding jobs and receipts after migration and repair forward.

S07 owns authorization. S09 requires real worker evidence. S10, S15, S17, S19, S22, S24, S28, S30, S34, S40, S47, S49, S51 and S56 must register ownership and use stable delivery identities. S63 must implement lifecycle obligations. S67 and S68 must retain drain, admission and release gates. S71 must rehearse recovery and retention. S07 is next and has not started.

UI draft set aside in ui-draft/. Review it when a step includes UI.

Owner direction from 13 December 2026: work locally only. Use scripts/verify locally. GitHub Actions and hosted checks are deferred by owner choice. Do not use remotes, branches, pushes or pull requests.
