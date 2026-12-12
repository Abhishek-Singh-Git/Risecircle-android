# Verification strategy

## Reproduce S01

Use Git, CPython **3.12.16** and the pinned uv **0.13.15** on Windows AMD64 or glibc Linux x86-64. The Windows runs are evidenced in [S01.txt](quality/evidence/S01.txt). Linux package resolution was checked separately. No Android, API, database or live service test exists yet.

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

For offline operation, add `--no-index --find-links DIR` to the pip command and `--wheelhouse DIR` to verification. Supply the matching uv wheel and locked dependency wheels there. Alternatively set `VERIFY_WHEELHOUSE` for verification only. The directory and installed packages stay outside Git. Missing or modified wheels block the run.

## Required checks

CI installs the same uv bootstrap and runs `python scripts/verify` on push and pull request. The command validates the Python and uv pins, rejects missing and unregistered suite files, exports with `uv export --locked --offline`, creates a fresh environment, runs binary-only `uv pip sync --require-hashes --strict`, then `uv pip check`, Ruff lint and format, strict mypy and each registered pytest suite. Tool output is private. Only stage labels, exit codes and counts are printed. No cache or test data survives in the checkout.

| Required suite under `backend/tests/` | Cases | Evidence |
| --- | ---: | --- |
| `smoke/test_configuration.py` | 1 | Actual environment reader, four modes, eight invalid names and missing production secret |
| `unit/test_environment.py` | 6 | Mode separation, immutable result, missing configuration, fresh reads |
| `security/test_denials.py` | 18 | Fifteen missing or invalid production secrets, two exception redactions and one display/log check |

Register each added `test_*.py` in `SUITES` in `scripts/verify`. A skipped, empty or failing suite cannot satisfy the step. Diagnose locally from `backend/` using `uv run --locked pytest -q tests/smoke/test_configuration.py`, `uv run --locked ruff check app tests ../scripts/verify` or `uv run --locked mypy app tests ../scripts/verify` with the pinned tools and registry access. Never print environment values.

## Clean and negative runs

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
