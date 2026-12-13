# Security requirements

## Release risk raised at S01

**Owner review requested now.** Obtain written clearance for the actual adult peer monitoring and last-activity design on the intended distribution channel (P1). Demonstrate supported, reversible temporary app control on physical devices, including withdrawal and recovery (P2). Neither has evidence. Both block launch. Consent alone cannot close these gates. Preserve the mandatory scope pending an explicit owner decision.

P3 is separate. No real operator credentials, deployments, spending, infrastructure or live integrations are approved. Keep real peer telemetry and enforcement disconnected.

## Installed S01 controls

The parser rejects missing or invalid modes, absent production secrets, obvious placeholders and repeating filler. No secret is generated or read from a file. Formatting settings omits the secret. Format checks cannot establish randomness. Use operator-generated random bytes. Never serialize or log the settings object or exception locals.

The runner passes only selected system variables to child processes and prints fixed check labels, exit codes and counts. It strips application secrets and test overrides. Secret files, local state, signing material and generated artifacts are ignored. Ignore rules cannot protect a deliberately tracked secret. Review staged files before publication.

The workflow uses push and unprivileged pull_request events, read-only contents, no supplied secrets, no persisted checkout credentials and no shared dependency cache. Actions use full reviewed commit IDs. The uv bootstrap and dependency installs require hashes and wheels. Never provide deployment or repository secrets to fork code. The workflow has been checked locally. The owner confirmed the hosted S01 run passed.

## Planned server policy

Deny by default. For every action and sensitive delivery recheck the live session, ownership or explicit delegated scope, membership, object relationship and current consent. Never authorize from Android, supplied user IDs, totals, stale tokens or queued messages. Prioritize revocation. Suppress locally at once, retry withdrawal first after reconnection and deny sensitive access while authority is uncertain.

Use Argon2id, short-lived JWT access tokens, rotated refresh credentials, HTTPS, private admin access through workforce OIDC and anti-abuse limits. Centralize soft-delete filtering. Hard-delete proof without retained copies. Appeals only use written statements, decision history and timestamps.

## Threat register

| Threat | Required control and evidence | State |
| --- | --- | --- |
| Wrong deployment mode or exposed secret | Strict parsing, redacted errors and negative tests | Local checks passed |
| Compromised dependency or fork | Hash locks, least privilege, no secrets, no writable checkout token | Local fault checks and workflow review passed. Hosted S01 checks confirmed by owner. |
| Coercive observation or stuck restriction | Current narrow grants, revoke-first handling and physical recovery tests | P1 and P2 open |
| Forged actor, credit or stale recipient | Service checks, forced RLS, live delivery checks and adversarial tests | Planned |
| Proof surviving deletion | Purge private objects and derivatives, exclude backups, test restore | Planned |
| Operator abuse or unbounded spend | Private identity, scoped audit and operator sign-off | P3 open |

## S02 diagnostic boundary

The source manifest declares a single exported launcher with no deep links or custom inputs. Internet permission is removed during merge, cleartext and backup are disabled, and there is no network client. The build disables the release variant. No production signing keys, permission grants or cloud resources are needed. LeakCanary and its diagnostic output are for debug builds only. Use synthetic drafts exclusively. Treat heap dumps, unfiltered Gradle output and device dumps as private.

The verifier checks the debug APK's identity and selected prohibited permissions, targets a temporary emulator only, and prints a limited summary. The packaged debug manifest includes LeakCanary's exported activity and launcher alias, storage and notification permission declarations, and the DUMP-protected ProfileInstallReceiver. No grants are requested by the harness. The S02 packaged manifest review confirmed these additional components. Restrict these APKs to controlled development devices and exclude LeakCanary from distribution. The APK passed checks for absence of Internet, camera, microphone, fine location and usage-stats permissions. Instrumentation summaries omit raw exceptions, user input and device dumps. All server authority, P1, P2 and P3 boundaries remain unchanged.

## S03 ingress and redaction

Only the internal application registers the two GET probes. Bind it to loopback or an isolated private listener. Never route public traffic to it. Host checks are additional validation. `RISECIRCLE_HTTP_HOST` defaults to `localhost` and accepts one explicit lowercase hostname without a wildcard. Forwarded headers, supplied request IDs, bearer strings and Android data grant no authority. Use Uvicorn with proxy and raw access logs disabled as shown in the test guide. No public schema UI, debug dumps or CORS middleware.

Application logs contain generated request_id, route template or null, latency_ms, status and null user_id and circle_id until trusted pseudonyms exist. No raw path, query, body, exception detail or credential is logged by the boundary. Health discloses no dependency names. Host, validation, exception, malformed payload and cancellation tests exercise these controls. Body collection enforces declared and streamed bounds with a five-second timeout. Denied routes exit before body parsing. Signed cursors provide integrity, not confidentiality. Public deployment, production ingress isolation, identity, rate limiting and secret provisioning have not been tested or enabled here.

## S04 database isolation

Separate NOLOGIN rise_owner, NOINHERIT migrator, api, worker and restricted_admin. Only the migrator assumes ownership. Never supply POSTGRES_PASSWORD or DB_MIGRATOR_PASSWORD to the API. Supply only its own DB_API_PASSWORD. No credentials in Alembic configuration. Migrations require local or test mode, loopback and the matching rise_local or rise_test database. Nonlocal runtime connections require verify-full and a trusted CA. Remote migrations are disabled. Bind SQL values and never log database URLs. The API, worker and restricted admin logins had neither superuser nor BYPASSRLS privileges. Each received SQLSTATE 42501 on CREATE TABLE in infra during the owner run.

## S05 review requirements

Only trusted middleware may populate verified_actor in ASGI scope. No headers or raw request values become SQL context. Transaction settings assume trusted service SQL and cannot protect against compromised database credentials. Use bound values and fixed identifiers. Keep the separate HMAC-SHA256 key server-only, at least 32 random bytes, stable across processes and throughout replay retention. Never log payloads, signatures or keys.

API and worker may insert selected columns and read matching actor, operation and scope. No updates or deletes. Restricted admin has audit read only with actor, audit.read operation and matching scope. The isolated NOLOGIN rise_purge role has retention-limited DELETE only. No runtime membership. Review every sensitive table for FORCE RLS, missing-context denials, connection reuse, recursion, grants and forged inserts. Keep these checks mandatory alongside Alembic drift checks.

## S06 queue review

The API has enqueue execution only. Workers use fixed queue functions and cannot directly modify queue rows. Definer functions run as the non-login owner with pg_catalog search path, fully qualified relations and PUBLIC execution revoked. The owner has an insert-only audit policy limited to scoped queue management outcomes. Workers and restricted admins can inspect queue_status. Review these grants and policies with every revision.

Use server-chosen event names and opaque identifiers only. Keep proof, credentials, observations, transport payloads and exception contents out of events and logs. Before adding any handler require current authorization and revocation checks plus provider deduplication where applicable. The registry records missing consumers explicitly. A missing handler fails delivery and cannot produce a successful receipt.
