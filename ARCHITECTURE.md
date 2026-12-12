# Architecture

## S01 boundary

The baseline is empty. S01 owns build reproducibility, a process-local configuration parser and its checks. The Android directory is reserved for Gradle. The service, app and infrastructure below are plans. Pin other tools at first use only. The versioned approval index belongs in `docs/decisions/` and currently has no entries.

## Planned client

Use a single Kotlin/Jetpack Compose Gradle application in `android/app/src/main/kotlin/<namespace>/{core,feature}`. Isolate packages. Use Hilt, typed Navigation Compose and injected clocks. A ViewModel uses a repository, then Retrofit/OkHttp with Kotlin Serialization. Room holds replaceable account-scoped projections, DataStore holds preferences, Keystore protects secrets and WorkManager handles durable work.

Restore ordinary UI state after recreation. Reconstruct authoritative state from local projections and REST after process loss. Never save secrets or proof in state bundles. Keep uncertain authority closed. Kotlin types use PascalCase and members use lowerCamelCase.

## Planned server

Use a Python modular monolith under `backend/app/{core,domains,adapters,jobs,admin}`. FastAPI ASGI router → Pydantic v2 schema → service and transaction → repository. Services own transactions. Repositories never commit. Use injected clocks, SQLAlchemy 2 async with psycopg 3, PostgreSQL 17 and Alembic exclusively. Keep domain boundaries explicit. Use snake_case for Python members and modules, SQL and wire names.

Durable jobs and outbox workers use PostgreSQL. Upstash Redis handles admission and transient hint fanout. Native WebSocket hints follow commit. REST repairs lost or duplicate hints. Use FCM, SES, private S3 and separate workforce OIDC.

## Repository and operations plan

Use `contracts/` for schemas and examples, `backend/tests/` for backend suites, `quality/fixtures/` for synthetic cross-cutting examples, `scripts/` for verification, and `ops/` for operations. Reserve empty roots without service stubs.

Docker Compose is planned for local infrastructure. GitHub Actions runs repository checks. Future P3-approved operations use Terraform, ECS/RDS, CloudWatch, OpenTelemetry and redacted Sentry. No infrastructure exists in S01.
