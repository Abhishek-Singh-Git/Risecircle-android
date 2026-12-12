# Interfaces

## S01

The starting repository has no public endpoints, event stream, OpenAPI artifact or consumer to migrate. The sole planned executable interface for this step is `scripts/verify`. It must return nonzero on missing required suites, configuration failures, tool errors or lock drift. Local and CI callers use the same entry point. No network listener belongs to S01.

## Planned public boundary

- Serve REST under `/v1`. Validate strict request DTOs. Evolve responses additively. Include UUID `id`, resource `version`, snake_case names and UTC RFC 3339 instants.
- Use a stable error envelope and paginated `{items,next_cursor,server_time}`. Exact schemas and examples belong in `contracts/openapi.json` and cross-language fixtures when the API exists.
- Require idempotency keys for retryable mutations. Never retry unsafe operations blindly. Duplicate requests must not duplicate effects.
- Emit hints only for committed changes. Recheck authorization at delivery and repair gaps through REST.
- Treat Android values, identifiers, scores, clocks and totals as untrusted. The server decides identity, authority and outcomes.

No versioned payload, migration, hint or HTTP behavior is introduced here.
