# Interfaces

## 2026-12-25 | H5 appeal discovery

Authenticated GET /v1/attempts/{attempt_id}/disputes returns the existing DisputeView for either party. Missing cases and nonparties receive 404. This read uses the existing disputes.read limits and case authorization. The POST on the same path remains the only opening action.

## 2026-12-25 | H2 challenge criteria

`AttemptView` includes optional nullable `required_unit` and `target_amount` on creation, decision, detail and challenge lists including history. Log challenges use the criteria locked at invitation. Manual proof has no criteria. Treat missing values as unknown on older responses. Only the participant may receive a private `bound_goal_id`. The server still checks ownership and unit compatibility on acceptance.

## 2026-12-14 | Client alignment at `18dfe5f`

The Android fixes introduced no server API delta. `PushWire.kt` and `PushRepository.kt` use `PUT` and `DELETE /v1/me/devices/{installation}`, `GET /v1/me/notification-preferences` and `GET /v1/inbox`.

S64 exposes `GET /v1/me/deletion-impact`, `POST /v1/me/deletion` and `GET /v1/erasure/receipts/{receipt_token}` on the backend. No Android calls to these three routes were found.

## PLANNED (from PRD)

`01_PRD_NOTES.md` Part 2 requires /v1, UUIDs, UTC RFC 3339, lower_snake_case, explicit nullability, ISO dates, IANA zones and units. Use `{error:{code,message,request_id,fields}}` and `{items,next_cursor,server_time}` with default 20 and maximum 50. Domain writes use a stable UUID Idempotency-Key. Use ETag and If-Match on versioned changes. Never replay one-use credentials.

| Status | Meaning |
| --- | --- |
| 200 / 201 / 202 / 204 | Read or update / created / accepted / empty |
| 400 / 401 / 403 / 404 / 405 | Malformed / invalid identity / visible denial / concealed or missing / method |
| 409 / 410 / 413 / 415 / 422 | Conflict / spent / oversized / unsupported media / invalid input |
| 429 / 500 / 503 | Limited with integer Retry-After / sanitized failure / unavailable |

### Planned endpoints absent from the current service

The following API entries are reference requirements from `02_STEP_DIGESTS.md`. Paths are relative to /v1 unless identified as separate ingress. The absence comparison uses `backend/app/main.py`, `backend/app/core/http/boundary.py` and `contracts/openapi.json`. Reserved and optional paths convey no authorization.

| Step | Planned interface | Status |
| --- | --- | --- |
| S10 | POST /auth/register(email,password,display_name,zone,terms_version,adult_confirmed) → 202 generic. POST /auth/otp/send(email,purpose) → 202. POST /auth/verify(email,code) → 204. | PRESENT_WITH_RECORDED_EVIDENCE |
| S11 | POST /auth/login(email,password) and /auth/refresh(refresh_token) → {access_token,refresh_token,expires_in,session_id}. POST /auth/logout and /auth/logout-all → 204. GET /me → own safe profile. | PRESENT_WITH_RECORDED_EVIDENCE |
| S12 | POST /auth/password/request(email) → 202. POST /auth/password/verify(email,code) → reset_grant. POST /auth/password/confirm(grant,new_password) → 204. | PRESENT_WITH_RECORDED_EVIDENCE |
| S15 | PATCH /me(display_name?,zone?) with version → profile, effective_at, server_time, local_date. Reject invalid IANA names. | PRESENT_WITH_RECORDED_EVIDENCE |
| S16 | Private /admin/login, /admin/callback, /admin/logout and /admin/cases. Public ingress returns 404. CSRF on mutations. | PRESENT_WITH_RECORDED_EVIDENCE |
| S17 | POST /reports(kind,target_id,reason), PUT/DELETE /blocks/{principal}, GET /blocks and private /admin/cases/safety routes. Unknown target denied. | PRESENT_WITH_RECORDED_EVIDENCE |
| S18 | POST /circles(name,capacity,password) → 201. GET /circles and /circles/{id}. POST /join-requests(name,password) → pending. GET /me/join-requests. DELETE /join-requests/{id}. POST /circles/{id}/rotate-secret. | PRESENT_WITH_RECORDED_EVIDENCE |
| S19 | GET /circles/{id}/members and /circles/{id}/requests. POST /join-requests/{id}/decision(accept or reject). POST /circles/{id}/leave, /circles/{id}/remove(member_id), /circles/{id}/transfer(successor_id), /circles/{id}/disband. POST /transfers/{id}/accept. GET /me/transfers. | PRESENT_WITH_RECORDED_EVIDENCE |
| S22 | GET /inbox, POST /inbox/{id}/read, GET/PUT /me/notification-preferences. Return only permitted destinations. | PRESENT_WITH_RECORDED_EVIDENCE |
| S23 | PUT /me/devices/{installation}(token,platform), DELETE same. Push contains opaque event_id and sync category only. | IMPLEMENTED |
| S24 | WSS /v1/events with subscribe/ack/hint. GET /sync?stream=&cursor= → scoped changes or snapshot_required. Auth close 4401/4403. No tokens in URL. | NOT_STARTED |
| S25 | GET/POST /circles/{id}/messages(text,client_uuid), DELETE /messages/{id}, PUT/DELETE /messages/{id}/reaction(kind). Return message version, safe author, counts. | BLOCKED_BY_OPEN_DECISION |
| S27 | POST /goals(title,target,unit), GET /goals and /goals/{id}, PATCH and DELETE /goals/{id}, GET /me/today → instances and local_date. | BLOCKED_BY_OPEN_DECISION |
| S28 | POST /goals/{id}/logs(client_uuid,amount,date) → 201 or existing. PATCH /logs/{id}(amount), DELETE same, GET /me/feed?date=&cursor=. Changed duplicate → 409. | NOT_STARTED |
| S29 | Use /me/today, /me/feed, /goals and /logs contracts. Server date rollover conflict requires review. Never silently change day. | NOT_STARTED |
| S30 | GET /goals/{id}/history?cursor= → date, kept, amount, target, streak, projection_version. Extend Today additively. | NOT_STARTED |
| S32 | POST /circles/{id}/contracts(helper,scopes,conditions,expires_at), GET /me/contracts, POST /contracts/{id}/accept, /decline, /revoke, /replace under contract. PUT /me/hidden-apps. | BLOCKED_BY_OPEN_DECISION |
| S34 | PUT /me/availability(circle_id,date,available), GET /me/assignments → scoped partners and expiry. | BLOCKED_BY_OPEN_DECISION |
| S36 | Reserved PUT /me/usage-days/{date}(generation,revision,observed_seconds,coverage,as_of,allowed_details), GET /contracts/{id}/usage → allowlisted summary only. Not mounted publicly. | NOT_STARTED |
| S37 | POST /contracts/{id}/nudges(message ≤160,version), GET /me/support. Internal reminder and partner-alert ports. Typed accepted, quota and revoked responses. | BLOCKED_BY_OPEN_DECISION |
| S38 | PUT /me/intervention-rules, POST /episodes/{id}/dismiss, internal evaluate(snapshot) → allowed effects. Sensitive remote routes test-only before P1. | BLOCKED_BY_OPEN_DECISION |
| S39 | Reserved POST /contracts/{id}/timeouts(app_ref,duration_seconds,episode_id), GET /me/timeouts, POST /timeouts/{id}/override. RestrictionPort.apply/stop/status. Test router only. | NOT_STARTED |
| S40 | Extend timeout response with queued, position and expires_at. POST /timeouts/{id}/cancel for entitled parties in test router. | NOT_STARTED |
| S44 | POST /circles/{id}/challenges(conditions,stakes,deadline,participant_ids,mode,proof_types or log_rule), GET /me/challenges and /attempts/{id}, POST /attempts/{id}/decision(choice,goal_id?). | BLOCKED_BY_OPEN_DECISION |
| S46 | POST /attempts/{id}/uploads(kind,bytes,sha256) → intent_id,url,required_headers,expires_at. POST /uploads/{id}/confirm → 202. GET /uploads/{id} returns owner status plus optional nullable asset_id (UUID) for a validated, unattached, unexpired asset on an eligible attempt. expires_at still describes the upload intent. No media URL or storage key in status. | H6A automation PASS |
| S48 | POST /attempts/{id}/submit(asset_id) → waiting_review,submitted_at,review_due_at. GET /attempts/{id} returns reviewer-safe state without media key. Submission rechecks the ready intent, asset binding, current parties and expiry in one transaction. An intent ID cannot replace an asset ID. | H6A automation PASS |
| S49 | POST /attempts/{id}/view-grants → signed gateway path + expiry. Authenticated GET /media/view/{opaque} no-store. POST /views/{id}/confirm → 204. Spent → 410 for entitled user. | NOT_STARTED |
| S51 | POST /attempts/{id}/review(verdict=pass or fail,expected_version) → outcome,reason,resolved_at,revision. Late vote returns authoritative settled result or 409 reload. | NOT_STARTED |
| S53 | POST /attempts/{id}/disputes(statement), GET /disputes/{id}, PUT /disputes/{id}/statement. Private /admin/cases/disputes/{id}/decide(outcome,reason,version). | BLOCKED_BY_OPEN_DECISION |
| S54 | GET /me/challenges?view=active,pending,resolved or history (one value). Reuse disputes API. Cursor by immutable ordering. | NOT_STARTED |
| S57 | GET /me/scores/{date}?circle_id= → wins,win_points,usage_available,usage_points nullable,total,version,provisional. Peer board never returns raw usage. | NOT_STARTED |
| S58 | GET /circles/{circle_id}/standings. GET /me/progression → XP,badges. | IMPLEMENTED |
| S59 | POST /circles/{id}/teams(format,week,member_ids), GET /me/team-invites, POST /team-invites/{id}/decision, rankings?format=individual,pair or team. | IMPLEMENTED |
| S62 | POST /circles/{id}/rituals, GET /me/rituals, POST /rituals/{id}/decision or /cancel, POST /occurrences/{id}/check-in. | IMPLEMENTED |
| O1 | POST /support/{id}/thanks → acknowledgment. Duplicate yields same record. | BLOCKED_BY_OPEN_DECISION |
| O2 | POST /contracts/{id}/voice-uploads and /voice-confirm under contract. Reuse authorized stream machinery with voice purpose only. | BLOCKED_BY_OPEN_DECISION |
| O3 | GET /goals/{id}/comeback → dates and suggested_target. No official PATCH. | BLOCKED_BY_OPEN_DECISION |
| O4 | GET /me/recaps/{round}, PUT /recaps/{round}/name-consent for named helper. Return sanitized statistics only. | BLOCKED_BY_OPEN_DECISION |
| O5 | POST /plans(helper_id,kind), POST /plans/{id}/decision or /cancel, GET /me/plans. | BLOCKED_BY_OPEN_DECISION |
| S64 | GET /me/deletion-impact → ownership blockers. POST /me/deletion(fresh_auth) → 202 opaque receipt or 409 transfer_required. Reconcile via an expiring high-entropy receipt, no account lookup. | IMPLEMENTED |
| S65 | GET /delete-account public information and form. POST /delete-account/request and /delete-account/verify plus confirmed request. GET /v1/erasure-status with receipt in header. | NOT_STARTED |
| S75 | Activate approved timeout routes plus POST /timeouts/{id}/ack(lease_version,state). Device acknowledgment never awards points or grants authority. | NOT_STARTED |

## OBSERVED IN REPO

Source for both probes and `/v1/auth/*` + `/v1/me` endpoints is `backend/app/main.py`, `backend/app/core/http/boundary.py`, `backend/app/core/http/wire.py`, `backend/app/domains/identity/{router,wire}.py`, and `backend/app/domains/sessions/{router,wire}.py`, exported in `contracts/openapi.json`.

| Method and path | Auth | Request and response | Errors | Idempotency | Step and status |
| --- | --- | --- | --- | --- | --- |
| GET /internal/live | Private listener, no credentials | No body. Health with status ok | Boundary 400, 413, 415, 500, 503 as applicable | Safe read, no key | S03 PRESENT_WITH_RECORDED_EVIDENCE |
| GET /internal/ready | Same | No body. Health with status ok or unavailable | Same plus readiness 503 with Health body | Safe read, no key | S03–04 PRESENT_WITH_RECORDED_EVIDENCE |
| POST /v1/auth/register | `PUBLIC` (10/IP/h) | `RegisterRequest(email,password,display_name,zone,terms_version,adult_confirmed)` → 202 `AcceptedResponse(status="accepted")` | 400, 422, 429 (integer Retry-After), 503 | Required `Idempotency-Key` | S10 PRESENT_WITH_RECORDED_EVIDENCE |
| POST /v1/auth/otp/send | `PUBLIC` (10/IP/h + 3/address/h) | `OtpSendRequest(email,purpose="verify_email")` → 202 `AcceptedResponse(status="accepted")` | 400, 422, 429 (integer Retry-After), 503 | No key | S10 PRESENT_WITH_RECORDED_EVIDENCE |
| POST /v1/auth/verify | `PUBLIC` (20/IP/15 min + 5/challenge) | `VerifyRequest(email,code)` → 204 empty | 400, 401 (`invalid_credentials`), 422, 429 (integer Retry-After), 503 | No key | S10 PRESENT_WITH_RECORDED_EVIDENCE |
| POST /v1/auth/login | `PUBLIC` (30/IP/15 min + 5 failures/account/15 min) | `LoginRequest(email,password,device_id?)` → 200 `SessionTokensResponse(access_token,refresh_token,expires_in,session_id)` | 400, 401, 422, 429 (integer Retry-After), 503 | No key | S11 PRESENT_WITH_RECORDED_EVIDENCE |
| POST /v1/auth/refresh | `PUBLIC` (30/IP/15 min) | `RefreshRequest(refresh_token)` → 200 `SessionTokensResponse(access_token,refresh_token,expires_in,session_id)` | 400, 401, 422, 429 (integer Retry-After), 503 | Single-use rotation | S11 PRESENT_WITH_RECORDED_EVIDENCE |
| POST /v1/auth/logout | `PROTECTED` Bearer RS256 + live session (`Withdrawal.REVOKE`) | Empty body → 204 empty | 400, 401, 429 (integer Retry-After), 503 | Safe repeat | S11 PRESENT_WITH_RECORDED_EVIDENCE |
| POST /v1/auth/logout-all | `PROTECTED` Bearer RS256 + live session (`Withdrawal.REVOKE`) | Empty body → 204 empty | 400, 401, 429 (integer Retry-After), 503 | Safe repeat | S11 PRESENT_WITH_RECORDED_EVIDENCE |
| GET /v1/me | `PROTECTED` Bearer RS256 + live session (`me.read`) | Empty body → 200 `ProfileView(id,email,display_name,zone,scheduled_zone?,scheduled_effective_at?,state,version,server_time,local_date,created_at)` | 400, 401, 429 (integer Retry-After), 503 | Safe read | S11, S15 PRESENT_WITH_RECORDED_EVIDENCE |
| PATCH /v1/me | `PROTECTED` Bearer RS256 + live session (`profile.update`) | `ProfilePatchRequest(version,display_name?,zone?)` → 200 `ProfilePatchResponse(profile,effective_at?,server_time,local_date,travel_gap_days)` | 400, 401, 409 (`version_conflict`/`pending_zone_change_exists`), 422, 429 (integer Retry-After), 503 | Required `Idempotency-Key` | S15 PRESENT_WITH_RECORDED_EVIDENCE |
| POST /v1/reports | `PROTECTED` Bearer RS256 + live session (`safety.report`) | `ReportCreateRequest(kind,target_id,reason)` → 202 `ReportAcceptedResponse(report_id,status,escalation_due_at)` | 400, 401, 404 (`unregistered`/`invisible`), 422, 429 (integer Retry-After), 503 | Required `Idempotency-Key` | S17 PRESENT_WITH_RECORDED_EVIDENCE |
| PUT /v1/blocks/{principal} | `PROTECTED` Bearer RS256 + live session (`safety.block.put`) | Empty body → 200 `BlockStateResponse(blocked_principal_id,active,updated_at)` | 400, 401, 422 (self-block), 429 (integer Retry-After), 503 | Idempotent | S17 PRESENT_WITH_RECORDED_EVIDENCE |
| DELETE /v1/blocks/{principal} | `PROTECTED` Bearer RS256 + live session (`safety.block.delete`) | Empty body → 204 empty | 400, 401, 422 (self-block), 429 (integer Retry-After), 503 | Idempotent | S17 PRESENT_WITH_RECORDED_EVIDENCE |
| GET /v1/blocks | `PROTECTED` Bearer RS256 + live session (`safety.block.list`) | Query `limit` (1–50) → 200 `BlockedListResponse(items,next_cursor,server_time)` | 400, 401, 422, 429 (integer Retry-After), 503 | Safe read | S17 PRESENT_WITH_RECORDED_EVIDENCE |
| POST /v1/circles | `PROTECTED` Bearer RS256 + live session (`circles.create`) | `CircleCreateRequest(name,capacity,password)` → 201 `CircleView` | 400, 401, 409, 422, 429, 503 | Required `Idempotency-Key` | S18 PRESENT_WITH_RECORDED_EVIDENCE |
| GET /v1/circles | `PROTECTED` Bearer RS256 + live session (`circles.list`) | Empty → 200 `CircleListResponse(items,next_cursor,server_time)` | 400, 401, 429, 503 | Safe read | S18 PRESENT_WITH_RECORDED_EVIDENCE |
| GET /v1/circles/{circle_id} | `PROTECTED` Bearer RS256 + live session (`circles.read`) | Empty → 200 `CircleView` (404 if non-member/pending) | 400, 401, 404, 429, 503 | Safe read | S18 PRESENT_WITH_RECORDED_EVIDENCE |
| POST /v1/join-requests | `PROTECTED` Bearer RS256 + live session (`circles.join_request`, 5/actor & 20/IP/15 min) | `JoinRequestCreateRequest(name,password)` → 201 `JoinRequestView` | 400, 401 (generic), 409, 422, 429, 503 | Required `Idempotency-Key` | S18 PRESENT_WITH_RECORDED_EVIDENCE |
| GET /v1/me/join-requests | `PROTECTED` Bearer RS256 + live session (`circles.join_request.list`) | Empty → 200 `JoinRequestListResponse` | 400, 401, 429, 503 | Safe read | S18 PRESENT_WITH_RECORDED_EVIDENCE |
| DELETE /v1/join-requests/{request_id} | `PROTECTED` Bearer RS256 + live session (`circles.join_request.withdraw`) | Empty → 204 empty | 400, 401, 404, 429, 503 | Idempotent | S18 PRESENT_WITH_RECORDED_EVIDENCE |
| POST /v1/circles/{circle_id}/rotate-secret | `PROTECTED` Bearer RS256 + live session (`circles.rotate_secret`) | `RotateSecretRequest(password)` → 200 `RotateSecretResponse` | 400, 401, 404, 422, 429, 503 | Required `Idempotency-Key` | S18 PRESENT_WITH_RECORDED_EVIDENCE |
| GET /v1/circles/{circle_id}/members | `PROTECTED` Bearer RS256 + live session (`circles.members.list`) | Empty → 200 `MemberListResponse` (block-filtered) | 400, 401, 404, 429, 503 | Safe read | S19 PRESENT_WITH_RECORDED_EVIDENCE |
| GET /v1/circles/{circle_id}/requests | `PROTECTED` Bearer RS256 + live session (`circles.requests.list`) | Empty → 200 `CircleJoinRequestListResponse` (leader only) | 400, 401, 403, 404, 429, 503 | Safe read | S19 PRESENT_WITH_RECORDED_EVIDENCE |
| POST /v1/join-requests/{request_id}/decision | `PROTECTED` Bearer RS256 + live session (`circles.join_request.decide`) | `JoinDecisionRequest(decision)` → 200 `JoinDecisionResponse` | 400, 401, 403, 404, 409, 422, 429, 503 | Required `Idempotency-Key` | S19 PRESENT_WITH_RECORDED_EVIDENCE |
| POST /v1/circles/{circle_id}/leave | `PROTECTED` Bearer RS256 + live session (`circles.leave`) | Empty → 200 `MembershipMutationResponse` | 400, 401, 404, 409 (owner), 429, 503 | Required `Idempotency-Key` | S19 PRESENT_WITH_RECORDED_EVIDENCE |
| POST /v1/circles/{circle_id}/remove | `PROTECTED` Bearer RS256 + live session (`circles.remove`) | `RemoveMemberRequest(member_id)` → 200 `MembershipMutationResponse` | 400, 401, 403, 404, 409, 422, 429, 503 | Required `Idempotency-Key` | S19 PRESENT_WITH_RECORDED_EVIDENCE |
| POST /v1/circles/{circle_id}/transfer | `PROTECTED` Bearer RS256 + live session (`circles.transfer.offer`) | `TransferOfferRequest(successor_id)` → 201 `TransferOfferView` | 400, 401, 403, 404, 409, 422, 429, 503 | Required `Idempotency-Key` | S19 PRESENT_WITH_RECORDED_EVIDENCE |
| POST /v1/transfers/{offer_id}/accept | `PROTECTED` Bearer RS256 + live session (`circles.transfer.accept`) | Empty → 200 `MembershipMutationResponse` | 400, 401, 403, 404, 409, 429, 503 | Required `Idempotency-Key` | S19 PRESENT_WITH_RECORDED_EVIDENCE |
| GET /v1/me/transfers | `PROTECTED` Bearer RS256 + live session (`circles.transfers.list`) | Empty → 200 `TransferListResponse` | 400, 401, 429, 503 | Safe read | S19 PRESENT_WITH_RECORDED_EVIDENCE |
| POST /v1/circles/{circle_id}/disband | `PROTECTED` Bearer RS256 + live session (`circles.disband`) | Empty → 200 `MembershipMutationResponse` | 400, 401, 403, 404, 409, 429, 503 | Required `Idempotency-Key` | S19 PRESENT_WITH_RECORDED_EVIDENCE |
| GET /v1/inbox | `PROTECTED` Bearer RS256 + live session (`notifications.inbox.list`) | Query `limit` (1–50) → 200 `InboxListResponse` (block/expiry-filtered) | 400, 401, 422, 429, 503 | Safe read | S22 PRESENT_WITH_RECORDED_EVIDENCE |
| POST /v1/inbox/{item_id}/read | `PROTECTED` Bearer RS256 + live session (`notifications.inbox.read`) | Empty → 204 empty (owner-only) | 400, 401, 404, 429, 503 | Idempotent | S22 PRESENT_WITH_RECORDED_EVIDENCE |
| GET /v1/me/notification-preferences | `PROTECTED` Bearer RS256 + live session (`notifications.prefs.read`) | Empty → 200 `NotificationPrefsResponse` (5 categories, default push off) | 400, 401, 429, 503 | Safe read | S22 PRESENT_WITH_RECORDED_EVIDENCE |
| PUT /v1/me/notification-preferences | `PROTECTED` Bearer RS256 + live session (`notifications.prefs.write`) | `NotificationPrefUpdateRequest` → 200 `NotificationPrefsResponse` | 400, 401, 422, 429, 503 | Idempotent | S22 PRESENT_WITH_RECORDED_EVIDENCE |
| POST /v1/auth/password/request | `PUBLIC` (10/IP/h + 3/address/h) | `PasswordResetRequest(email)` → 202 `AcceptedResponse(status="accepted")` | 400, 422, 429 (integer Retry-After), 503 | No key | S12 PRESENT_WITH_RECORDED_EVIDENCE |
| POST /v1/auth/password/verify | `PUBLIC` (20/IP/15 min + 5 failures/challenge) | `PasswordResetVerifyRequest(email,code)` → 200 `ResetGrantResponse(reset_grant,expires_in)` | 400, 401, 422, 429 (integer Retry-After), 503 | Single-use OTP | S12 PRESENT_WITH_RECORDED_EVIDENCE |
| POST /v1/auth/password/confirm | `PUBLIC` (20/IP/15 min) | `PasswordResetConfirmRequest(reset_grant,new_password)` → 204 empty | 400, 401, 422, 429 (integer Retry-After), 503 | Single-use grant | S12 PRESENT_WITH_RECORDED_EVIDENCE |

| Present endpoint outside PRD | Classification and evidence |
| --- | --- |
| None identified | No NOT_IN_PRD endpoint. S07 PRESENT_WITH_RECORDED_EVIDENCE synthetic routes in `backend/tests/integration/limits/harness.py` are confined to tests. |

- S03, S05 PRESENT_WITH_RECORDED_EVIDENCE. `backend/app/core/http/boundary.py` validates keys and compares resource versions. No ETag emitter or If-Match parsing was found there. `backend/app/core/idempotency/guard.py` handles authorized replay. No versioned public resource exists yet.
- S06 PRESENT_WITH_RECORDED_EVIDENCE. `backend/app/core/outbox/events.py` and `quality/fixtures/jobs/event.json` define `{event_id,stream,seq,kind,resource_id,version,occurred_at}`. S24 NOT_STARTED. `backend/app/core/http/boundary.py` closes WebSockets with 1008. No live hints, recipient checks or REST gap recovery are wired.
- S07 PRESENT_WITH_RECORDED_EVIDENCE. `backend/app/core/http/contracts.py` documents the 429 header. `backend/app/core/http/boundary.py` sets it only for RateLimited. A generic HTTPException(429) would omit it. No public action currently triggers this edge.

---

## Historical implementation records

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

## S07 admission contract

`Admission.limit(action, dimensions)` returns normally on admission. The existing error envelope and server request ID are unchanged.

| Result | HTTP contract |
| --- | --- |
| Exhausted capacity | 429 `rate_limited` with a positive integer `Retry-After` in seconds, rounded up to cover every exhausted window |
| Shared admission unavailable or safety database unavailable | 503 `unavailable` without a quota delay |
| Missing verified safety actor | 401 before the database call |
| Denied object after admission | The owning service retains S05 authorization and concealment |

The only generated diff adds the required header to the 429 component in [OpenAPI](contracts/openapi.json). No paths or JSON examples changed. One actor shares 120 requests per minute across ordinary operations. Anonymous traffic shares 60 per minute per canonical IP. Server-specified Action rules can add actor, normalized target and IP windows in the same call. Target-specific rules require a server-resolved target before calling the service. No such routes are registered. Withdrawal.REVOKE, EXIT and DELETE have independent buckets. 120 per actor per safety operation per minute is a provisional engineering assumption. Set `SAFETY_LIMIT_PER_MINUTE` explicitly and consistently across public API replicas. Validate at S67 load testing. No client input selects this path.

## S08 client contract - PASS (owner-run Windows verification)

No REST path, backend handler, OpenAPI or JSON fixture changed. ResourceRepository accepts relative domain paths, opaque cursors and a preallocated UUID for Idempotency-Key. Use the protected option only with server-side replay guarantees. The app has no live route binding. Wire models parse canonical UUIDs, positive versions, ISO dates, UTC instants, nullable cursors and additive response fields. Unknown error codes map to unavailable.

Ordinary calls use 5/15/25 second connect, read and total budgets. At most three attempts for reads and explicitly protected writes, with jitter and integer Retry-After as a lower bound on transient transport errors or 408, 429 and 502–504. Long waits end the call without early replay. No automatic 401 refresh. Unprotected writes send once. Uncertain mutations require reconciliation. The isolated transfer adapter has a 90-second budget and no credential forwarding or redirect following.

## S09 contract fuzzing, schema compatibility, and test trust - PASS (owner-run Windows verification)

Shipping `create_app()` and `create_internal_app()` contracts and `contracts/*.json` remain unchanged (`PUBLIC == {}`, `paths == {}`). `backend/tests/contracts/test_wire.py` and `quality/e2e/foundation/test_foundation.py` explicitly fail if shipping OpenAPI paths become non-empty, required components/headers (`Envelope`, `Error`, `PageRequest`, `Resource`, `ResourcePage`, `rate_limited` `Retry-After`) regress, or `contracts/*.json` / `quality/fixtures/jobs/event.json` drift. Backward compatibility with S03-era baseline `429` envelopes and `page`/`event` fixtures is verified in Python (`test_foundation.py`) and covered in Android (`TransportTest.kt` + `FoundationTest.kt`).

Schemathesis `4.35.3` fuzzes the isolated `fixture_app.py` contract across positive and negative modes, verifying status conformance, schema conformance, `Envelope`, empty `fields`, and UUID v4 `X-Request-ID`. On Android, `ResourceRepository` adds internal `TestTransportTrust` and `authHeader` hooks restricted to loopback HTTPS in tests, while `Transfers` remains strictly without credentials or custom trust.
