# Interfaces

## S01

No public endpoints, event stream, OpenAPI artifact or consumer exist. There is no API diff. These are developer interfaces.

| Interface | Contract |
| --- | --- |
| `python scripts/verify` | Run locally or in CI from the root. Zero indicates all registered suites passed. A missing, empty, skipped or failing suite, invalid lock, install error or quality failure returns nonzero. |
| `--wheelhouse DIR` or `VERIFY_WHEELHOUSE` | Optional local package directory for an offline run. The flag takes precedence. The same hashes and checks are mandatory. |
| `app.core.config.load_settings(source=None)` | Read a supplied string mapping or the current environment on every call. Return frozen `Settings` or raise `ConfigurationError` without input values. |
| `APP_ENV` | Required, exact and case-sensitive. Accept only `local`, `test`, `stage` or `prod`. No fallback, normalization or environment merging. |
| `APP_SECRET` | Mandatory in prod, otherwise absent or valid. Require 64 hex characters and reject repeated filler. Never synthesize a secret. |

## Planned public boundary

- Serve REST under `/v1`. Validate strict request DTOs. Evolve responses additively. Include UUID `id`, resource `version`, snake_case names and UTC RFC 3339 instants.
- Use a stable error envelope and paginated `{items,next_cursor,server_time}`. Exact schemas and examples belong in `contracts/openapi.json` and cross-language fixtures when the API exists.
- Require idempotency keys for retryable mutations. Never retry unsafe operations blindly. Duplicate requests must not duplicate effects.
- Emit hints only for committed changes. Recheck authorization at delivery and repair gaps through REST.
- Treat Android values, identifiers, scores, clocks and totals as untrusted. The server decides identity, authority and outcomes.

No versioned payload, migration, hint or HTTP behavior is introduced here.

## S02 developer interfaces - exercised in the debug shell

| Kotlin interface | Responsibility |
| --- | --- |
| `core.navigation.AppGraph.Root()` | Compose entry point for the two typed development routes. No external route inputs or protected destinations. |
| `core.concurrency.AppDispatchers` | Inject main, io and default CoroutineDispatchers. Tests can substitute controlled schedulers. |
| `core.concurrency.Clock.now()` | Return a java.time.Instant for diagnostics. Never determine authorization, deadlines or scores. |

The shared verifier now also requires Android. Its wheelhouse applies to Python only. A backend-only green result cannot close S02. No new REST operation, event, OpenAPI artifact or wire change.
