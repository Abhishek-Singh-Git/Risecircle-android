# Privacy, Erasure & Revocation Runbook (S66 Checkpoint)

Cross-domain operational verification checklist for account erasure and revocation across S43, S55, S61, S62, S63, S64, and S65. Local verification only; no live deployment is configured in this repository.

## 1. Entry Paths & Leader Blocker Preflight

Both deletion entry points invoke `erasure.begin_deletion(...)` and enqueue `erasure.cascade.requested` -> `erasure.cascade.run`:

1. **In-app path**
   - `GET /v1/me/deletion-impact`: returns `can_delete: false` and active owned circles when the user leads any active circle.
   - `POST /v1/me/deletion`: returns `409` (`transfer_required`) while any active circle is owned, `401` on wrong password, `202` with opaque one-time `receipt_token` once clear.
   - Clear leadership blockers via `POST /v1/circles/{id}/transfer` + `POST /v1/transfers/{offer_id}/accept` (multi-member circle) or `POST /v1/circles/{id}/disband` (solo circle).
2. **Public web path (`/delete-account`)**
   - `GET /delete-account` never mutates state; sets CSRF cookie with `Cache-Control: no-store`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`.
   - `POST /delete-account/request` is anti-enumerating (`202`), rate-limited, and dispatches a 6-digit `account_deletion` OTP (10-min TTL).
   - `POST /delete-account/verify` validates purpose-bound OTP, reveals owned-circle blockers (`409`) only after inbox ownership is proven, or issues a single-use `erasure.web_deletion_grants` token (`<= 5 min` TTL).
   - `POST /delete-account/confirm` requires explicit `confirm_irreversible=yes`, consumes the grant once under principal lock, re-checks owned circles, and returns `202` with the one-time receipt token.

## 2. Immediate Revocation & Receipt Polling

After `202` acceptance:
- `identity.principals.state` transitions to `deleting` (then `tombstone` on cascade completion).
- `sessions.sessions` and `sessions.refresh_tokens` are revoked (`revoked_at IS NOT NULL`, `revoked_reason = 'account_terminated'`).
- `devices.device_bindings` rows are deleted.
- Verify existing JWTs, refresh tokens, `POST /v1/auth/login`, `GET /v1/sync`, `GET /v1/circles/{id}/members`, and `GET /v1/media/view/{opaque}` fail immediately (`401`/`403`/`410`).
- Poll status via `GET /v1/erasure-status` with header `X-Erasure-Receipt: <token>` (`Cache-Control: no-store`; missing/malformed/unknown/duplicate returns `404`). Legacy `GET /v1/erasure/receipts/{token}` remains supported.

## 3. Cross-Domain Cascade & Crash/Resume Recovery

`CASCADE_HANDLERS` (`backend/app/domains/erasure/service.py`) execute idempotently in order:
1. `sessions.revoke`
2. `identity.scrub` (sets `identity.principals.state = 'tombstone'`)
3. `goals.purge`
4. `social.purge`
5. `competition.recompute`
6. `rituals.cancel`
7. `media_disputes.scrub`

Recovery checklist if a worker stops mid-cascade:
1. Inspect `erasure.erasure_requests` and `erasure.erasure_tasks` under authorized owner/break-glass access (never place raw receipt tokens or PII in tickets).
2. Re-run `execute_erasure_cascade(session, request_id=...)` (or redrive `erasure.cascade.run`). Completed tasks in `erasure.erasure_tasks` are skipped; remaining steps complete atomically.
3. Confirm exactly 7 `completed` task rows, exactly 1 `deletion_completed` event in `erasure.erasure_journal`, `identity.principals.state = 'tombstone'`, and `GET /v1/erasure-status` returns `status: "completed"`.
4. Confirm expired/consumed web grants are purged by `erasure.purge_expired_web_deletion_grants(limit)`.

## 4. Retention, Hard Media Deletion & O1–O5 Audit

- **Hard media deletion vs metadata retention**: Proof bytes are purged immediately on review confirm (`confirm_view_and_purge`), lease expiry (`run_media_purge_sweep`), orphan upload sweep (`sweep_orphan_uploads`), or unattached expiry (`sweep_unattached_assets`), independent of 180-day `challenges.*` / `disputes.*` metadata retention.
- **Retention sweep (`run_retention_sweep`)**: Purges expired pending principals, OTPs, usage days, inbox items, chat messages, closed old challenges, and audit events while keeping `competition.xp_balances`/`badge_grants` and challenges with open disputes.
- **Optional features (`O1`–`O5`)**: Confirm zero tables prefixed with `helpers.`, `voice_notes.`, `comebacks.`, `recaps.`, or `plans.` exist in either `schema_v1` metadata or live `pg_tables`.
- **RLS & role isolation**: Confirm `FORCE ROW LEVEL SECURITY` on `erasure.erasure_requests`, `erasure.erasure_tasks`, `erasure.erasure_journal`, `erasure.web_deletion_grants`, `infra.retention_runs`, and `infra.purge_receipts`, and verify `PUBLIC` has zero `EXECUTE` on `erasure.*`, `identity.*deletion*`, and `infra.purge_expired_chunk`.

## 5. Canary Personal-Data Scan

Before closing an erasure incident or checkpoint, confirm zero canary personal-data strings and zero raw receipt tokens appear in:
- `erasure.erasure_requests`, `erasure.erasure_tasks`, `erasure.erasure_journal`, `erasure.web_deletion_grants`
- `infra.audit_events`, `infra.outbox_events`, `infra.jobs`
- `GET /v1/erasure-status`, `GET /v1/erasure/receipts/{token}`, and `/delete-account` responses
- Pre-production external stores (when provisioned): CDN caches, object storage buckets, telemetry/crash pipelines, and admin pages.

## 6. Local Verification Commands (Windows PowerShell)

```powershell
Set-Location backend
.\.venv\Scripts\ruff.exe check tests\security\lifecycle ..\quality\e2e\privacy
.\.venv\Scripts\ruff.exe format --check tests\security\lifecycle ..\quality\e2e\privacy
.\.venv\Scripts\mypy.exe --strict tests\security\lifecycle ..\quality\e2e\privacy
.\.venv\Scripts\pytest.exe -p no:cacheprovider -v tests\security\lifecycle\test_erasure_lifecycle_matrix.py ..\quality\e2e\privacy\test_privacy_erasure_checkpoint.py
```

Android builds, Gradle, and emulator/device drills are **not** run in the assistant sandbox; run them locally when UI/device verification resumes.

## 7. Known Product Gaps & Open Findings (2026-12-21 S66 Run)

Do not treat S66 backend erasure as defect-free until these verified findings are resolved and re-tested:

1. **Attached proof submission blocks erasure cascade (`ForeignKeyViolation`)**: `challenges.submissions.asset_id` references `media.media_assets.id` with `ON DELETE RESTRICT` (`s48_001.py:27`), so `DELETE FROM media.media_intents WHERE owner_id = p_pid` inside `erasure.run_cascade_step('media_disputes.scrub')` (`s64_001.py:261`) fails with `IntegrityError` (`fk_submissions_asset_id_media_assets`) whenever the erased user has a submitted media asset.
2. **Scheduled credit recreates XP and `member_days` for tombstoned principals**: `reconcile_day` (`backend/app/domains/competition/credits/service.py:23-191`) does not check `identity.principals.state = 'active'`; invoking it after cascade completion re-inserted `competition.xp_balances` (`xp_total=10`) and `competition.member_days`.
3. **Open circle memberships remain after erasure**: neither `erasure.begin_deletion` nor `erasure.run_cascade_step` (`s64_001.py:137-268`) closes `circles.membership_periods` (`ended_at IS NULL` remained on 2 rows for the tombstoned user).
4. **Leftover `competition.teams` row**: `competition.recompute` (`s64_001.py:245-252`) withdraws `roster_members` and removes `xp_balances`/`badge_grants`/`member_days`/`standings` but leaves `competition.teams` rows referencing the tombstoned `created_by`.
5. **Concurrent login race can return HTTP `500`**: when `begin_deletion` transitions `identity.principals.state` to `'deleting'` between `sessions.login_lookup` and `sessions.issue_session` (`s11_001.py:139`), PostgreSQL raises `ERRCODE='22023' ('principal not active')` and `backend/app/domains/sessions/service.py:120-135` does not translate it to `401`.
6. **Inventory & object-storage wiring gaps**:
   - `admin.case_access_audits`, `admin.case_assignments`, `admin.oidc_auth_states`, and `admin.role_bindings` exist in live migrations but are outside `RETENTION_INVENTORY` (plus `infra.outbox_events`, `infra.mutation_keys`, `infra.handler_receipts`, `admin.admin_*`).
   - `execute_erasure_cascade` takes only `AsyncSession` (no `StoragePort`), so DB row deletion of `media.media_intents` does not invoke `storage.delete_object` for any unpurged object bytes.

## 8. Honest Limitations (Offline Devices, Processors & Deferred UI)

- **Offline Android devices**: Server-side erasure revokes sessions, refresh tokens, and push bindings immediately, blocking any further API/sync access on reconnect. It **cannot** remotely wipe data already stored on an offline device (Room `risecircle.db`, encrypted refresh vault, WorkManager jobs, cached proof frames, or OS notification tray) until the device reconnects and processes revocation/tombstone refresh, or the user clears app data / uninstalls.
- **Storage adapter / processor delay**: Local verification runs against `InMemoryStorageAdapter` (`ops/compose/storage.yaml` configures local MinIO). Real S3/R2 bucket conditional PUT/hard-delete/CDN invalidation, email/FCM processor delays, and 35-day DB backup erasure replay remain pre-production gates.
- **UI/UX & physical device checks deferred**: No Android emulator inspection of Room tables, notification tray, keystore material, or peer tombstone rendering was executed in this phase; those belong to the future GUI/device verification phase.
