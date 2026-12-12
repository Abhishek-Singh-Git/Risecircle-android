# Architecture

## S01 boundary

The initial charter preceded all code. The only application module is `backend/app/core/config.py`. It reads explicit settings into a frozen object and imports no service. Every call re-reads its input. No import-time settings, persistence or external side effects are required. Android is reserved for Gradle. The service, app and infrastructure below are plans. Pin other tools at first use only. There are no decision entries under `docs/decisions/`.

| Installed repository interface | Version or responsibility |
| --- | --- |
| `.python-version`, `backend/pyproject.toml` | CPython 3.12.16, uv 0.13.15, pytest 9.2.0, Ruff 0.17.7 and mypy 2.4.1. Git 2.55.0.windows.3 was already installed. |
| `quality/uv-bootstrap.txt`, `backend/uv.lock` | Hash-checked bootstrap and transitive wheels for Windows AMD64 and glibc Linux x86-64. Windows executed. Linux resolution only. |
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
