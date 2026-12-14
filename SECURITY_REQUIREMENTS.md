# Security requirements

## 2026-12-14 | Verified privilege and dependency boundaries

- The worker lacks `SELECT` on `identity.principals`. S64 test fix `6fae6d9` checks the tombstone through a fresh admin connection with `SET ROLE rise_owner`. Production privileges remain unchanged.
- Feature repositories must obtain bearer tokens only through `sessions.withAuthenticatedCall`. Supply `"Bearer $token"` to `@Header("Authorization")` on SupportApi and InterventionsApi. Never install a static or global bearer header.
- Owner review of the `verification-metadata.xml` additions in `e68685c` found only standard Google/Maven artifacts, including Firebase BOM 34.1.0, Messaging 25.0.0, Data Transport 3.1.9, Play services 18.x, coroutines-play-services 1.10.2 and error_prone_annotations 2.26.0.

## PLANNED (from PRD)

`01_PRD_NOTES.md` Parts 2 and 4 and `02_STEP_DIGESTS.md` define the following controls.

- S10–12 require Argon2id at 64 MiB, three iterations and parallelism one in a bounded pool. Password length 15–128. Verify JWT algorithm, signature, trusted kid, issuer, audience, type, subject, sid, jti, iat, exp and nbf with at most 30 seconds leeway. Access lasts ten minutes. Recheck live account and session. Rotate 256-bit refresh secrets once under lock, retain keyed digests, cap families at 30 days, revoke family and sockets on reuse. Lost responses require reauthentication.
- S07 and later require 120/min per actor and 60/min per anonymous IP. Login failures 5/account and attempts 30/IP per 15 minutes. OTP or reset sends 3/address and 10/IP hourly. Verification 5/challenge and 20/IP per 15 minutes. Join 5/actor and 20/IP per 15 minutes. Nudges and timeouts 5/min per actor and target. Messages and reactions 30/min. Upload grants 5/min and 30/day. Cap sockets and stream bytes. Keep daily effects in PostgreSQL.
- Log only allowlisted operational fields. Exclude raw identifiers, addresses, credentials, bodies, signed URLs, media, observations and exception details. One assigned reviewer may redeem proof once. Delete irreversibly after viewing. No archive, backup or appeal copy.

| Resource | Required authority |
| --- | --- |
| Account, goals, logs, feed | Active owner. Narrow eligibility result for evaluation |
| Join | Requester for own request. Leader decides with pending state and locked capacity |
| Roster, rituals, standings, chat | Current eligible member, matching circle, audience and block filters |
| Monitoring | Doer control, exact accepting helper, live version, scope, app, time and capability gates |
| Intervention | Qualified helper or narrow service plus stage, assignment, cap and device checks |
| Challenge and proof | Invited participant owns attempt. Assigned reviewer alone within live unspent window |
| Appeals and safety cases | Scoped parties and assigned workforce admin with MFA, private allowlist, no self-review, audited reads and writes |
| Jobs | Named worker, narrow routines and live reauthorization |

## OBSERVED IN REPO

S03–06 PRESENT_WITH_RECORDED_EVIDENCE. See `backend/app/core/http/boundary.py` for sanitized logs and closed ingress, `backend/app/core/security/context.py` for verified actor scope and `backend/migrations/versions/s05_001.py`, `s06_001.py` in that directory for forced RLS and worker grants. S07 PRESENT_WITH_RECORDED_EVIDENCE applies to `backend/app/core/limits/service.py`, `backend/app/adapters/redis/windows.py` and `backend/migrations/versions/s07_001.py`. Ordinary and safety baselines exist. Live Redis evidence is recorded in `quality/evidence/S07.txt`. 120 per actor per safety operation per minute is a provisional engineering assumption. Set `SAFETY_LIMIT_PER_MINUTE` explicitly and consistently across public API replicas. Validate at S67 load testing. Startup rejects missing values and values outside 1 through 32767. Never derive this setting from client data.

S10 PRESENT_WITH_RECORDED_EVIDENCE applies to `backend/app/domains/identity/`, `backend/app/jobs/email/otp.py`, `backend/app/adapters/mail/`, and `backend/migrations/versions/s10_001.py`: Argon2id (64 MiB, t=3, p=1) in a bounded thread pool (`max_workers=2`), 15–128 char password length preserved verbatim, email trim/lower normalization, 6-digit purpose-bound `OTP_HMAC_KEY` digests (10 min expiry, 5 attempts, 60s resend cooldown, worker-generated OTP with stale-generation rejection), rate limits (`3/address/h`, `10/IP/h`, `20 verify/IP/15 min`), `FORCE RLS` with narrow `SECURITY DEFINER` pre-auth functions, and no OTP/recipient in jobs or telemetry. See `quality/evidence/S10.txt`.

S11 PRESENT_WITH_RECORDED_EVIDENCE applies to `backend/app/core/security/jwt.py`, `backend/app/core/security/context.py`, `backend/app/core/http/boundary.py`, `backend/app/domains/sessions/`, `backend/app/jobs/sessions/invalidation.py`, and `backend/migrations/versions/s11_001.py`: RS256 access tokens (10-min TTL, `<= 30s` skew, trusted `kid` overlap, `iss`, `aud`, `typ="access"`, `sub`, `sid`, `jti`, `iat`, `nbf`, `exp`, fail-closed `stage`/`prod` key checks, no JWT-sourced roles), 256-bit opaque refresh tokens stored as `REFRESH_HMAC_KEY` digests with single-live-successor enforcement and committed family-wide reuse revocation, login throttling (`5 failures/account/15 min` + `30/IP/15 min`), `Withdrawal.REVOKE` on logout, live-session DB verification on every protected route, and `FORCE RLS` on `sessions.*`. See `quality/evidence/S11.txt`.

S12 PRESENT_WITH_RECORDED_EVIDENCE applies to `backend/app/domains/identity/recovery/`, `backend/app/jobs/email/otp.py`, and `backend/migrations/versions/s12_001.py`: separate `password_reset` OTP purpose, identical address/IP throttles (`3/address/h` request, `5 failures/challenge` + `20/IP/15 min` verify) applied to missing/pending accounts, single-use `reset_grant` (`<= 5 min` TTL, `OTP_HMAC_KEY` digest, never in links/logs/replay table), and atomic credential version increment + all-session revocation (`session.invalidated` outbox) under principal lock. See `quality/evidence/S12.txt`.

S14 PRESENT_WITH_RECORDED_EVIDENCE: `backend/tests/security/auth/test_auth_security_matrix.py`, `quality/e2e/auth/test_auth_checkpoint.py`, and `AuthCheckpointTest.kt` verify invalid `iss`/payload/stale `sid`/OTP replay/`user_id` injection rejections, pooled connection RLS isolation, zero canary secret leakage in logs, killed-worker recovery, dropped-response rotation revocation, reset-vs-refresh race revocation, and post-logout protected route denial (`quality/evidence/S14.txt`).

S15 PRESENT_WITH_RECORDED_EVIDENCE applies to `backend/app/core/time/civil.py`, `backend/app/domains/profile/`, `backend/app/jobs/boundaries/processor.py`, and `backend/migrations/versions/s15_001.py`: server-authoritative UTC `Clock` + effective-dated `zone_periods` (no client clock or device-zone authority, no backdating, `<= 1` pending zone change scheduled after the current competition week, overlap credit freeze), `FORCE RLS` on `profile.{zone_periods,day_boundaries,week_zone_snapshots}` with narrow `SECURITY DEFINER` routines, `Idempotency-Key` + optimistic `version` check on `PATCH /v1/me`, and owner-only profile access (`quality/evidence/S15.txt`).

S16 PRESENT_WITH_RECORDED_EVIDENCE applies to `backend/app/admin/`, `backend/app/core/audit/port.py`, and `backend/migrations/versions/s16_001.py`: separate admin ASGI entry (`create_admin_app`) with `restricted_admin` DB role and distinct `ADMIN_OIDC_AUDIENCE`, server-side OIDC Authorization Code + PKCE `S256` + `nonce` + `state` + mandatory MFA `amr`, 15 min idle / 8 h absolute session timeouts, trusted proxy allowlist, `HttpOnly`/`SameSite=lax`/secure cookies, restrictive CSP + Jinja2 autoescaping, session-bound CSRF on mutations, mobile Bearer token rejection, assignment-scoped case visibility (`CaseAuthorizationPort`), and append-only `admin.case_access_audits` (`quality/evidence/S16.txt`). Public ingress returns `404` for `/admin/*`.

S17 PRESENT_WITH_RECORDED_EVIDENCE applies to `backend/app/domains/safety/`, `backend/app/admin/safety/`, `backend/app/jobs/safety/processor.py`, and `backend/migrations/versions/s17_001.py`: fail-closed UGC policy and target-resolver registries (`UnregisteredPolicyError`, `TermsRequiredError`, `TargetNotVisibleError`), self-block denial (`422`), bidirectional block enforcement (`safety.is_blocked`), atomic cleanup hooks + `safety.relationship.blocked` outbox event, `Idempotency-Key` + rate-limited (`10/actor/h`, `20/IP/h`) reporting without proof/evidence copies, 24 h escalation deadline (`safety.escalate_if_overdue`), private `/admin/cases/safety` queue scoped by assignment without reporter disclosure, and `FORCE RLS` on `safety.*` (`quality/evidence/S17.txt`). Child-safety & moderation governance note: adults 18+ only (`D01`), in-app reporting channels route to assigned moderators with 24 h escalation (`D06`), and live moderation staffing, escalation owner, and legal reporting procedures remain an open pre-launch gate (`D06`, `P1`).

S18 PRESENT_WITH_RECORDED_EVIDENCE applies to `backend/app/domains/circles/` and `backend/migrations/versions/s18_001.py`: global Unicode NFKC + casefold circle name normalization, Argon2id invitation-secret hashing (`12–128` chars) with constant-time dummy verification and generic `401` responses, `5/actor` & `20/IP` per 15 min join throttling, block policy enforcement on joins (`safety.is_blocked`), pending-request isolation (no circle read), leader-only secret rotation cancelling open requests, deferred leader-membership constraint trigger, and `FORCE RLS` on `circles.*` (`quality/evidence/S18.txt`).

S19 PRESENT_WITH_RECORDED_EVIDENCE applies to `backend/app/domains/circles/membership/`, `backend/app/core/authorization/circles.py`, `backend/app/jobs/membership/processor.py`, and `backend/migrations/versions/s19_001.py`: `FOR UPDATE` circle-row locking + DB-enforced capacity guard trigger (`trg_membership_capacity_guard`), live-membership authorization checks on every roster/decision/exit/transfer/disband action, atomic single-leader transfer with successor-only acceptance and cancellation on exit, owner exit denial until transfer or disband, and `circles.membership.revoked`/`circles.disbanded` outbox cleanup fanout (`quality/evidence/S19.txt`).

S22 PRESENT_WITH_RECORDED_EVIDENCE applies to `backend/app/domains/notifications/`, `backend/app/jobs/notifications/processor.py`, and `backend/migrations/versions/s22_001.py`: default push off (`push_enabled=false`), recipient local quiet hours (`22:00-08:00`), opaque inbox summaries (no raw chat, proof, usage, OTP, or admin reason), dispatch-time & read-time block filtering (`safety.is_blocked`), owner-only inbox reads/mark-read, and `FORCE RLS` on `notifications.*` (`quality/evidence/S22.txt`).

Secret handling paths only: `backend/app/core/config.py`, `backend/app/core/db/runtime.py`, `backend/app/core/limits/service.py`, `backend/app/adapters/redis/windows.py`, `backend/app/domains/identity/security.py`, `backend/app/core/security/jwt.py`, `backend/app/domains/sessions/security.py`, `ops/compose/compose.yaml`, `.gitignore`. No credential values reproduced. No automated secret scan performed.

### Risk register

Status mapping and paths for each cited step are in `IMPLEMENTATION_STATUS.md` and `ARCHITECTURE.md`. Future controls are absent from `backend/app/`, `android/app/src/main/` and `ops/`. Planned entries follow their step's NOT_STARTED or BLOCKED_BY_OPEN_DECISION classification. Mitigated-in-code covers the named component only.

| Part 4 risk | Treatment | Scope |
| --- | --- | --- |
| Critical · policy conflict or impossible enforcement | planned | S72–75 channel and consumer device evidence |
| Critical · coerced surveillance or stale grants | planned | S32–41 live grants and withdrawal |
| Critical · IDOR or RLS leakage | mitigated-in-code | S05 scoped SQL only. Object policies remain future work |
| Critical · credential theft or administrator abuse | planned | S10–16 rotating sessions and isolated workforce identity |
| Critical · proof exposure or replay | planned | S46–51 single-use grants and irreversible purge |
| Critical · double resolution or award | planned | S51–58 one result and ledger reconciliation |
| Critical · data resurrection | planned | S63–71 purge and recovery barrier |
| High · offline or fabricated telemetry | planned | S35–36 freshness and unknown status |
| High · harassment, noisy automation or helper burnout | planned | S34–40 quotas, availability and exit |
| High · travel, DST and retroactive edits | planned | S15, S28 zone periods and edit windows |
| High · bottleneck or stalled async work | missing | S04 wait-time metrics absent from backend/app/core/db/runtime.py. S07 load evidence outstanding |
| High · silent AI drift | mitigated-in-code | S01 scripts/verify rejects unregistered suites. Cannot detect all scope drift |
| High · Android process loss, OEM delays or ANR | mitigated-in-code | S02 diagnostic restoration only. OEM scheduling remains open |
| High · social gaming or unfair rank | planned | S56–61 independent score oracle |
| High · deployment mismatch | planned | S67–71 gated rollout, restoration and compatibility |

---

## Historical implementation records

## Release risk raised at S01

**Owner review requested now.** Obtain written clearance for the actual adult peer monitoring and last-activity design on the intended distribution channel (P1). Demonstrate supported, reversible temporary app control on physical devices, including withdrawal and recovery (P2). Neither has evidence. Both block launch. Consent alone cannot close these gates. Preserve the mandatory scope pending an explicit owner decision.

P3 is separate. No real operator credentials, deployments, spending, infrastructure or live integrations are approved. Keep real peer telemetry and enforcement disconnected.

## Installed S01 controls

The parser rejects missing or invalid modes, absent production secrets, obvious placeholders and repeating filler. No secret is generated or read from a file. Formatting settings omits the secret. Format checks cannot establish randomness. Use operator-generated random bytes. Never serialize or log the settings object or exception locals.

The runner passes only selected system variables to child processes and prints fixed check labels, exit codes and counts. It strips application secrets and test overrides. Secret files, local state, signing material and generated artifacts are ignored. Ignore rules cannot protect a deliberately tracked secret. Review staged files before publication.

The current workflow uses manual dispatch only, read-only contents, no supplied secrets, no persisted checkout credentials and no shared dependency cache. Actions use full reviewed commit IDs. The uv bootstrap and dependency installs require hashes and wheels. Never provide deployment or repository secrets to fork code. The workflow has been checked locally. The owner confirmed the hosted S01 run passed.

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

At S02 the source manifest declared a single exported launcher with no deep links or custom inputs. At that step Internet permission was removed during merge, cleartext and backup were disabled, and there was no network client. The build disables the release variant. No production signing keys, permission grants or cloud resources are needed. LeakCanary and its diagnostic output are for debug builds only. Use synthetic drafts exclusively. Treat heap dumps, unfiltered Gradle output and device dumps as private.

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

## S07 admission review

Require a separate random 32-byte server secret encoded as 64 hex characters in LIMIT_HMAC_KEY. Use the same value on all replicas. Changing it resets bucket identity. HMAC-SHA256 separates baseline, operation, dimension and safety keys. Never log the key, client address, target, Redis credentials or values. Keep Redis ephemeral and disable eviction of live counters. A lost, timed-out or malformed admission result fails closed. Never count in process as a fallback.

Keep Uvicorn proxy processing and raw access logs disabled. TRUSTED_PROXY_CIDRS is empty by default. Configure only proxies that append the observed sender or overwrite untrusted input. The service ignores forwarding from other peers and walks one bounded X-Forwarded-For chain right to left to the first untrusted IP. Reject malformed trusted chains and normalize IPv4-mapped peers. A proxy header never identifies an actor.

REDIS_PASSWORD is required. Local and test hosts must be 127.0.0.1. Stage and production configuration requires a single host label under upstash.io, TLS 1.2 or higher, certificate validation and hostname checks. Only configuration was tested. No provider was contacted. Before release, verify the selected primary, script support, password permissions, eviction policy, capacity and latency under P3.

Only trusted middleware may supply verified_actor. Safety uses server-selected operations and subject scope. The service derives the bucket token and PostgreSQL validates context. Compromised service credentials are outside this trust boundary. Admission never replaces a live session, consent check, object policy, business quota or replay guard. Live grants, concurrency and outage assertions are pending.

## S08 client review - PASS (owner-run Windows verification)

The manifest now requests INTERNET, keeps cleartext disabled and disables backup. The verifier still rejects camera, microphone, fine location and usage access. No body logger, cookie store, refresh path or production endpoint was added. Only isolated JVM tests opt in to HTTP loopback. Transfers require a listed HTTPS host on port 443 with no URL credentials. Do not log a URL, command, DTO, decrypted source or exception details.

Use Android Keystore AES-256-GCM with provider-generated 12-byte IVs and authenticated generation and operation IDs. Key loss or tampering must prevent transmission. DataStore holds only a non-sensitive motion preference. Saved state cannot create an account binding. Workers require fresh authorization and must not treat a local ID or phase as server authority. No optimistic business UI is installed. Future reversible log and message previews must roll back on denial or failure and reconcile uncertainty.

The [owner run](quality/evidence/S08.txt) verified APK permissions, fresh IVs, tamper and key loss handling, saved-bundle exclusion, generation isolation and separate-process recovery.

## S09 checkpoint security review - PASS (owner-run Windows verification)

- **No shipping test routes or credentials**: `backend/tests/contracts/test_wire.py` and `quality/e2e/foundation/test_foundation.py` verify `PUBLIC == {}`, `create_app()`/`create_internal_app()` expose zero paths across `local`/`test`/`stage`/`prod`, AST scans confirm `backend/app/` never imports `quality/` or `tests/`, and `create_foundation_app` refuses any `APP_ENV` other than `test`.
- **Server-derived authority**: `fixture_app.py` binds `verified_actor` exclusively via HMAC-SHA256-signed bearer tokens (`TokenAuthority`), rejecting missing/forged credentials and spoofed `X-Actor` headers with `401`.
- **Isolated Android test trust**: `Transport.kt` permits `TestTransportTrust` only when `allowTestLoopback = true` and `origin` is `https://localhost` or `https://127.0.0.1` (without URL credentials). Production `http://` or non-loopback custom trust fails closed (`IllegalArgumentException`). `AndroidManifest.xml` keeps `usesCleartextTraffic="false"` and `allowBackup="false"`.
- **Redaction and leakage checks**: `test_foundation.py` asserts sanitized `500` responses and `risecircle.http` logs contain no canary values, tracebacks, or `Bearer` credentials. Emulator TLS/APK/process-isolation checks await the owner-run Windows gate.
