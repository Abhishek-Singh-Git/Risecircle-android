# Verification strategy

## S01 acceptance

Record actual commands, counts and evidence in [the ledger](IMPLEMENTATION_STATUS.md). Every local and CI check must use `scripts/verify`. Start twice from independent clean checkouts with a locked install, lint, type checks and positive and negative environment tests. Break a real smoke assertion, prove rejection, restore it and rerun. A missing mandatory suite must fail. No live service, Android build, API or schema exists in this step.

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
