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

S01 and S02 added no HTTP behavior. The first implemented boundary is recorded below.

## S02 developer interfaces - exercised in the debug shell

| Kotlin interface | Responsibility |
| --- | --- |
| `core.navigation.AppGraph.Root()` | Compose entry point for the two typed development routes. No external route inputs or protected destinations. |
| `core.concurrency.AppDispatchers` | Inject main, io and default CoroutineDispatchers. Tests can substitute controlled schedulers. |
| `core.concurrency.Clock.now()` | Return a java.time.Instant for diagnostics. Never determine authorization, deadlines or scores. |

The shared verifier now also requires Android. Its wheelhouse applies to Python only. A backend-only green result cannot close S02. No new REST operation, event, OpenAPI artifact or wire change.

## S03 implemented HTTP contract

| Listener and request | Response |
| --- | --- |
| Internal GET `/internal/live` | 200 with `{"status":"ok"}` |
| Internal GET `/internal/ready` | 200 with `{"status":"ok"}` while started and healthy, otherwise 503 with `{"status":"unavailable"}` |
| Public health, docs and unknown paths | 404, no redirect or disclosure |
| Both listeners at `/v1` and subpaths | 401 pending identity, including requests with credentials |

The public allowlist is empty. [OpenAPI](contracts/openapi.json) has shared components and no operations. Internal and test-only routes are excluded. No prior v1 operation changed. Add domain operations under `/v1` only. Preserve existing fields and evolve outputs additively.

Errors use `{"error":{"code":"...","message":"...","request_id":"...","fields":[]}}`. The server generates a new UUID per request and returns it in `X-Request-ID`. Fields remain empty to avoid reflecting inputs. Readiness has the status-only response above. [Error examples](contracts/errors.json) cover 400, 401, 403, 404, 405, 409, 410, 413, 415, 422, 429, 500 and 503. Examples do not imply a live business route.

Requests use strict DTOs, bounded strings, explicit nullability and finite numbers. Reject unknown keys, coercion, duplicate JSON keys and unsupported media. JSON bodies are UTF-8, at most 65,536 bytes. Responses use allowlisted fields, UUID identifiers, positive integer versions, UTC RFC3339 instants, ISO calendar dates and unit suffixes such as `duration_ms`. See [scalars](contracts/scalars.json) and [page](contracts/page.json).

List input defaults to 20 and permits 1 through 50. Return `{items,next_cursor,server_time}` with null at the end. Order by the same time and UUID tuple as the continuation position or use a stable sequence. Clients must treat cursors as opaque. HMAC-SHA256 binds the position and 15-minute expiry to the authenticated actor and canonical filters including route. Supply a server key of at least 32 bytes. Never put secrets in the signed position. Reauthorize every page.

### Conventions for future domain handlers

Use 200 for reads and updates, 201 for creation, 202 for asynchronous acceptance and 204 for empty success. Require a single `Idempotency-Key` in canonical hyphenated UUID form on business writes. The `write_key` dependency validates syntax only. Persist actor, operation, key, request binding and outcome atomically before supporting replay. Compare the authorized current ID and version with `require_current` and enforce the version in the write transaction. A mismatch is 409. Never retry sensitive requests blindly. No mutation or retry mechanism is enabled.

## S04 readiness registration

The internal readiness registry adds a 1.5 second PostgreSQL schema usage probe. A failed check returns 503 with status unavailable. Liveness stays independent. Test mode without DB_PORT keeps the isolated S03 HTTP harness. The live database test confirmed readiness changed from 200 to 503 after the container stopped. No new public routes, DTO or fixture changes.

## S05 guarded operations

No new endpoint or fixture change. UUID keys supersede the unused S03 free-form test input. Invalid or missing keys return 422, duplicate headers 400. Missing verified identity is 401. A hidden or revoked target returns 404 even on replay. Only after fresh authorization does a changed payload return 409 or a matching replay return the existing reference. Same key under another subject is independent. No response body is retained.

## S06 internal delivery contract

See [event fixture](quality/fixtures/jobs/event.json). event_id, stream and resource_id are UUIDs. seq and version are positive integers. kind is a registered identifier and occurred_at is a UTC instant. Unknown fields are rejected. No HTTP, Android, OpenAPI or socket changes.

Call enqueue with the source session, exact declared handlers and stable IDs. An identical event returns false on re-enqueue. Conflicting identities fail. schedule promotes due work, claim returns an optional lease, finish commits the guarded effect once, and manage supports scoped redrive of dead work and revocation of open work. Revocation fences late database completion and cannot recall an external call. Redrive and revoke record the operator in the same transaction. No public management path.
