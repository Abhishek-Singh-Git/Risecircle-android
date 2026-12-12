# Architecture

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

Docker Compose is planned for local infrastructure. GitHub Actions runs repository checks. Future P3-approved operations use Terraform, ECS/RDS, CloudWatch, OpenTelemetry and redacted Sentry. No infrastructure exists in S01.

## S02 Android shell - verified on API 37

A single debug application lives under `android/app/src/main/kotlin/dev/risecircle/shell/`. The development namespace is reversible. `ShellApplication` initializes Hilt. `MainActivity` hosts an injected typed graph with two real developer destinations, Lab and Details. No auth substitute or product destinations exist.

The Lab back-stack entry owns its Hilt ViewModel. The route collects immutable StateFlow with the lifecycle and hoists edit and retry actions. The loading, ready and error states describe a local clock read only. Each started lifecycle observes a key. Disposal removes its observer. The ViewModel guards duplicate starts across recomposition, re-entry and rotation, cancels replaced work and rejects stale results. After process loss a new owner checks again. No SharedFlow is necessary. Reserve it for expendable effects.

The counter in remember resets on recreation. The rememberSaveable counter and bounded SavedStateHandle draft are eligible for saved-state restoration. Never restore an identity, consent or decision from this state. Main owns UI state, Default runs diagnostic computation and IO is reserved for future blocking calls. The shell has none.

### Planned routing after feature validation

Signed out leads to identity and only after validation to Today. Signed-in destinations are Today, Circles, Challenges, Rankings and Profile. Today owns private wellbeing and recovery. Circles owns support, chat and rituals. Challenge attempts own evidence and appeals. Inbox is protected. Install routes only when their features exist. Recheck session and authorization before entering protected screens.

### Build inputs

The version catalog is `android/gradle/libs.versions.toml`. Gradle 9.3.1 and its wrapper have verified SHA-256 values. The local launcher is Temurin 17.0.20.1+1. Compile/target 37, min 29 and Build Tools 36.0.0 match the [AGP 9.1.1 compatibility table](https://developer.android.com/build/releases/agp-9-1-0-release-notes) and [Android 17 setup](https://developer.android.com/about/versions/17/setup-sdk). AGP uses built-in Kotlin with Compose and serialization plugins 2.3.20, KSP 2.3.6, Hilt 2.59.2 and AndroidX Hilt 1.3.0.

The catalog also pins Compose BOM 2026.03.00 including Material 3, Activity 1.13.0, Lifecycle 2.10.0, Navigation Compose 2.9.8, coroutines and coroutines-test 1.10.2, serialization core 1.9.0, JUnit 4.13.2, AndroidX test JUnit 1.3.0, runner 1.7.0, Turbine 1.2.1 and debug-only LeakCanary 2.14. The initial Windows debug build produced both APKs. Revision 3 strictly pins Espresso Core 3.7.0 for instrumentation because Compose UI Test 1.10.5 requested 3.5.0, which relies on legacy MessageQueue internals. See [Android 17 guidance](https://developer.android.com/about/versions/17/changes/messagequeue). The revised clean build and all seven emulator tests passed. Independent transitive checksum verification, other Android versions and physical devices remain outside this evidence. SDK repository packages such as emulator and platform-tools can change revision. The local inventory is in [S02 evidence](quality/evidence/S02.txt).
