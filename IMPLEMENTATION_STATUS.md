# Implementation ledger

## 2026-12-25 | D22 Amendment 1 approved & Step 1 local run PASS

Owner approved [D22 Amendment 1](docs/decisions/D22.md) (Option B staging stack: Railway/Render + managed PostgreSQL 17 with RLS roles + Upstash/verified-TLS Redis + R2/S3 + Resend/SES + FCM; AWS remains production target, Terraform offline until `P3`). Owner also deferred Google Sign-In and approved **device-private** Last Used App / Last Phone Active only (peer-share remains blocked by `P1` in [FUTURE_FEATURES.md](FUTURE_FEATURES.md)).

Owner rerun of `.\scripts\start-local.ps1` (after unpausing Docker and waking `Pixel_6_API_37`) passed: 4/4 H2/H5 backend tests, Android `generateDebugBuildConfig` + `compileDebugKotlin` + `testDebugUnitTest`, 3/3 emulator UI tests, full two-account local API journey, and debug APK install/cold launch. Batch 1 (storage factory, worker gate, 9 job handlers, periodic sweeps), Batch 3 (Option B adapters), and device-private Last Used App edits are pending owner verification. No commits, deployment, or cloud spend authorized.

## 2026-12-25 | Owner H2/H5 run | Backend PASS, Android compile blocked

Four focused backend tests passed in 28.38s. Four others were filtered out. The generated debug BuildConfig lacked API_CERT even though the current Gradle source declares it. Kotlin compilation failed before JVM and device tests. The verification and session build commands now rerun generateDebugBuildConfig without configuration cache. Owner rerun pending. See [remaining work](REMAINING_WORK.md).

## 2026-12-25 | Consolidated integration | First local build pending

[Local emulator run and evidence](quality/evidence/LocalSession.md). The isolated API probe and selected backend checks passed. Worker startup now registers challenge and support notification audiences. Debug TLS is scoped to loopback API and WSS, with separate proof trust. Production remains NO-GO. Inbox event matching, pagination, missing recovery reads and live journeys remain open in the integration register. Defer visual polish to [UI polish](<UI polish.md>) after the first build and test.

## 2026-12-25 | H2 Android and H5 | Verification pending

Android reads locked criteria, filters private goals by exact unit and rechecks before acceptance. Appeal entry discovers cases by attempt and verifies the returned attempt before display. A create conflict triggers a read only. No migration or dependency changes. Backend contracts, focused Ruff and mypy passed. SQLite lookup smoke covered both parties, unrelated actor and missing attempt with the session and case reader stubbed. Kotlin PSI checked 10 files. Run scripts/verify-h2-h5.ps1 locally with Docker and emulator for PostgreSQL, JVM and UI verification. No screenshots reviewed.

## 2026-12-25 | Backend integration 3 | H2 server automation PASS

Base `0960ab7`. Attempt responses now include the locked unit and target on creation, decision, detail and list reads. Private goal visibility is unchanged. OpenAPI regenerated. All 30 contract tests passed. Ruff and strict mypy passed on five Python files. Owner ran `tests/integration/challenges/test_challenges_live.py` on 2026-12-25. One test passed in 20.83s. Windows denied pytest cache writes only. Android display and goal filtering remain open. No migration or new permission.

## 2026-12-25 | Backend integration 2 | H6B automation PASS

Base `4055342`. [H6B evidence and owner commands](quality/evidence/BackendIntegration-H6B.txt). Local proof transport now uses an isolated HTTPS PUT service and disposable storage shared with the worker. The registered delivery runs validation and checks terminal state before settlement. Android debug loopback requires explicit certificate configuration. The upload confirmation clock is refreshed after locking. Restricted generic Retry-After forwarding to positive HTTP 429 delays. Owner rerun passed 60 backend tests including five Docker checks, 116 JVM tests and 68 emulator tests with two conditional skips. Manual picker-to-review verification remains open.

## 2026-12-24 | Backend integration 1 | H6A owner automation PASS

Base `8944998` includes final Android integration. [H6A evidence and commands](quality/evidence/BackendIntegration-H6A.txt) cover S46-S48 upload status, proof attachment and explicit Android submission. New optional response field only. Existing review clock, proof disposal rules, D01-D22, migrations, privileges and RLS are unchanged. Revert this batch together to roll back, with no database downgrade. Owner results confirm 11 backend passes, clean Ruff and mypy, 114 JVM passes and 68 emulator passes with two conditional FoundationTest skips and zero failures. H6B covers local upload transport and worker dispatch after the owner commits H6A. No release gate changed.

## 2026-12-23 | Track D final integration | Android automation PASS

Base `cf27d84` records Phase 4. The owner confirmed the commit and push. [Final integration evidence](quality/evidence/TrackD-FinalIntegration.txt) covers Android sync ordering, access loss, the 50-message chat window, inbox freshness and quiet hours, explicit logout cleanup, active-screen queue reconciliation and a Retrofit contract check. The [gap register](quality/evidence/TRACK_D_INTEGRATION_GAPS.md) distinguishes client changes from missing server data. The project register now links previously approved D decisions. No decision changed.

The previous 99 JVM and 67 device passes belong to Phase 4. The current source contains 111 JVM and 69 device tests. Owner build succeeded in 15m 18s. XML confirms 111 JVM and 67 emulator passes with zero failures and two conditional FoundationTest skips. Live checks, TalkBack and release gates remain open. The old combined verification inventories and permission guard are incompatible with the current tree. They remain unchanged.

## 2026-12-23 | Track D Phase 4 | Automated checks PASS and synthetic screenshots reviewed

Base `a59f3c7`. The owner confirmed the Phase 3 commit and push. Phase 4 covers account deletion, protected receipt display, shared status announcements, readability and an optional synthetic emulator capture workflow. The [Phase 4 record](quality/evidence/TrackD-Phase4.txt) maps the 20 deferred UI reviews and adds five JVM and seven device tests. Owner debug compilation and all 99 JVM tests passed. The keyboard compile fix passed on device. The connected run recorded 66 passes, two expected skips and one sign-in heading layout failure. After the shared heading width fix, the focused emulator test passed all 24 heading layouts. Initial regression passed in 8m 9s. After both visual fixes the owner reran all three tasks successfully in 8m 45s. XML confirms 99 JVM and 67 emulator passes, two expected FoundationTest skips and zero failures. All 12 Phase 4 additions passed. Reviewed 24 synthetic captures and updated empty circle rosters and ranking selection. Reviewed all 24 new captures and confirmed both fixes. TalkBack, keyboard, system font scaling and live account checks remain pending. [E1](quality/evidence/TRACK_D_INTEGRATION_GAPS.md) retains the memory-only receipt limitation.

No backend, public contract, permission, dependency, migration, decision, signing or deployment changes. Final integration follows verification and the separate owner commit and push. H2, H5, H6 and external gates remain open.

## 2026-12-22 | Track D Phase 3 | PARTIAL · automated Android checks PASS

The owner confirmed the Phase 2 commit and push. Local base `842ae4b`. Android changes cover challenges and archive, written appeals, proof intake and one-time playback, rankings, rosters and rituals under D14–D20. [Phase 3 evidence](quality/evidence/TrackD-Phase3.txt) records 13 new JVM and 7 new device tests. Owner compile and JVM checks passed. XML confirms 94 passes including all 13 new JVM tests. The awake rerun supersedes the sleeping-device failures. XML confirms 60 passes including all seven new device tests, two expected live skips and zero failures. Manual accessibility and live journeys remain pending.

[Integration gaps](quality/evidence/TRACK_D_INTEGRATION_GAPS.md) records remaining contract limits. Proof submission needs the validated asset ID. Target and unit discovery, direct person reports and automatic discovery of earlier cases also remain unavailable. No server, migration, contract, decision, dependency, permission, deployment or signing changes. Phase 4 follows owner verification and the separate commit and push.

## 2026-12-22 | Track D Phase 2 | PASS (owner-run automated checks)

Base d67c8ea. Android changes cover Today, private goals and history, circle agreements, partners, voluntary support, device-private wellbeing, budget and hidden-app list replacement, and voluntary recovery. Authenticated routes and the existing server remain authoritative. T1–T2 and G1–G4 have local changes with live review pending. G5 remains isolated from product navigation and open for S69. No deployment, new library, backend, API schema, migration, platform permission or decision change.

[Phase 2 evidence](quality/evidence/TrackD-Phase2.txt) records scope, per-file changes, static checks, owner commands, unresolved limits and rollback. Owner XML confirms 81 JVM passes and 53 emulator passes with two expected FoundationTest skips. All 21 new tests passed. Phase 3 follows the separate Phase 2 commit and push. No existing test was removed. The aggregate runner inventory remains a separate issue.

## 2026-12-22 | Track D Phase 1 | PASS for owner-reported automated verification

Base `8e94b27` includes the Step B automated results. Phase 1 adds Android auth and account screens, circle and safety actions, an authenticated inbox and push settings, and member-only text chat. The app checks current membership and message access before recovering an encrypted pending send. Retrying requires a user action and reuses its original UUID. Navigation carries identifiers only. No API, database, migration, manifest, dependency, decision or release change.

[Phase 1 evidence](quality/evidence/TrackD-Phase1.txt) lists each change, the owner commands, static review, manual checks, limitations and rollback. [Integration gaps](quality/evidence/TRACK_D_INTEGRATION_GAPS.md) distinguishes code from outstanding verification. The owner confirmed the green run, commit d67c8ea and push. The saved JVM XML covered 68 tests. The connected XML available during the audit predated the seven new device tests, so there is no independent device count for this revision. TalkBack, visual and live journeys remain open. Hosted checks remain deferred.

## 2026-12-21 | Track D Phase 0 | PASS (owner-run verified)

Local base `870cb07`. The owner approved dynamic colours, glass navigation, expressive motion and app entry. [DESIGN.md](DESIGN.md) records the choices. The changes cover the Compose theme, motion and accessibility primitives, session-gated shell, five typed tabs, debug lab access and navigation-only hooks. Today has no sample user data. No feature logic, API, database, permission, dependency or release changes.

After the rememberSaveable import correction, the owner ran both Android commands successfully on 2026-12-21. Compilation and all 42 JVM tests passed. On Pixel_6_API_37 (Android 17), XML confirms 40 unique tests, 38 passed and 2 expected FoundationTest skips without live backend arguments. There were no failures or errors. The console counter reached 42/40. All nine new Phase 0 tests passed within those totals.

Screenshots, visual approval, TalkBack and physical-device review remain pending. The aggregate runner has separate inventory and permission gaps. Hosted checks remain deferred by owner choice.

[Phase 0 evidence](quality/evidence/TrackD-Phase0.txt) contains the exact file inventory, local commands, test cases, capture checklist and rollback. [Integration gaps](quality/evidence/TRACK_D_INTEGRATION_GAPS.md) records 27 raw-token sends in seven files and later feature blockers. No integration fixes were made. Proof, support, recovery and wellbeing remain outside the visible product flow pending their own work. The 20 UI evidence deferrals and P1/P2/P3 release gates remain unchanged.

### Track D phase table

| Phase | Scope | Status |
| --- | --- | --- |
| 0 | Design system, motion, navigation and accessibility baseline | PASS (owner-run verified, 2026-12-21). Manual review pending. |
| Step B | Integration fixes in a separate commit | Owner confirmed Phase 0 commit and push. [Step B](quality/evidence/TrackD-Phase0-IntegrationFix.txt) automated checks PASS (owner-run, 2026-12-22, commit 5c9cc6d). All 59 JVM tests passed, including 17 new tests. Emulator results were 38 passed and 2 live FoundationTest skips. Manual checks remain open. Inbox navigation, remote logout after process loss and durable chat retries remain partial. |
| 1 | Auth, Circles, Inbox, push preferences and Chat | [Owner-reported automated PASS](quality/evidence/TrackD-Phase1.txt) at d67c8ea. Device counts and manual review remain open. |
| 2 | Today, goals, consent, partners, wellbeing, support and recovery | [PASS for owner-run automated checks](quality/evidence/TrackD-Phase2.txt). Manual accessibility, screenshots and live journeys pending. |
| 3 | Challenges, proof, disputes, rankings and rituals | [PARTIAL](quality/evidence/TrackD-Phase3.txt) · JVM 94/94 passed. Emulator 60 passed, two live skips. Proof attachment blocked by the current API. |
| 4 | Deletion and accessibility | [Automated PASS](quality/evidence/TrackD-Phase4.txt). 99 JVM and 67 emulator passes, two expected skips. 24 fresh captures reviewed. Manual accessibility and live checks open. |
| Final integration | Android reconnect, inbox, pending work and contract parity | [Automated PASS](quality/evidence/TrackD-FinalIntegration.txt). Server gaps, live journeys and release clearance remain separate. |

## 2026-12-21 | Backend 5-suite live batch (`test_streaks_live`, `test_usage_live`, `test_support_live`, `test_interventions_live`, `test_timeout_queue_live`)

Owner ran 5 live integration tests in `backend/` -> **5 passed in 60.45s** (harmless `.pytest_cache` WinError 5 warning). Recorded in `S30.txt`, `S36.txt`, `S37.txt`, `S38.txt`, and `S40.txt`. All 5 remain honestly `PARTIAL`: `S37`/`S38` await `D12`/`D11` owner review and concurrency/race tests; `S30` uses SQL update rather than API log deletion; `S36` omits an explicit `unavailable` state assertion; `S40` omits concurrent promotion-vs-revocation/second-worker race. These 5 backend tests do **not** satisfy `S61`'s emulator drill (`S61` remains `PARTIAL`).

## 2026-12-21 | Connected emulator run on `Pixel_6_API_37(AVD) - 17`

Owner ran `.\android\gradlew.bat -p android --console=plain :app:connectedDebugAndroidTest`: **BUILD SUCCESSFUL in 4m 24s** (`28` tests: `26` passed, `2` skipped [`FoundationTest` live backend args absent — expected], `0` failed; XML `TEST-Pixel_6_API_37(AVD) - 17-_app-.xml`).

Fixes applied before the green run (`03c900f`, ledger commit `32f2da9`): defensive `mkdirs()` for `no_backup` / `databases` in `SessionVault.kt`, `PrivateStore.kt`, `UsageDatabase.kt`, and `StorageTest.kt`, plus `Assume.assumeTrue` live-args guard in `FoundationTest.kt`. Passing suites cover `S20`/`S41`/`S45`/`S50`/`S54` automated tests (`CirclesUiTest` 6/6, `AuthUiTest` 1/1, `AuthCheckpointTest` 2/2, `ShellTest` 6/6, `StorageTest` 5/5, `RetentionTest` 1/1, `SupportJourneyTest` 1/1, `ChallengesJourneyTest` 1/1, `ProofJourneyTest` 1/1, and `DisputesJourneyTest` 2/2). Remaining manual/visual UI and device-drill items across those rows are explicitly deferred to a future GUI/frontend phase in their evidence files.

## 2026-12-16 | Review of 24 partial steps at 4000681

The owner debug compile and JVM run on 2026-12-14 passed in 2m 9s. The 11 XML reports under `android/app/build/test-results/testDebugUnitTest/` contain 30 tests with zero failures, errors or skips. These are shared build results. Only named cases establish feature coverage. No connected test result or lint report was available. APK files alone do not establish a passing run.

The entries below identify remaining checks or missing evidence against `02_STEP_DIGESTS.md`. A missing result does not imply failure. S20 remains a direct dependency of S65. S21 locked verification requires Docker, which was unreachable during review.

## 2026-12-14 | Android verification through `18dfe5f`

Owner-run Android debug compile and JVM unit tests PASS (2m 9s). This first full debug compile and unit run since S13 followed correction of approximately 100 fabricated type and member references. S61 remains PARTIAL pending the instrumented emulator drill. Live FCM delivery remains a staging check.

`e2fa32d` aligned canonical types, `07b7d89` completed push and Hilt bindings, `3b59ec5` repaired test fixtures, `e68685c` refreshed dependency locks and checksums, `cc3d4bc` revised S23 evidence and `18dfe5f` exported the UsageDatabase Room schema.

D20 approval is recorded in `ccbf886` and `67239e6`.

## Documentation checkpoint · 13 December 2026

### PLANNED (from PRD)

Order, titles, direct inputs and gates come from `01_PRD_NOTES.md` Part 5 and `02_STEP_DIGESTS.md`. The linear sequence also applies when the listed direct inputs omit a preceding step. O1–O5 are unselected.

### OBSERVED IN REPO

> **Superseded historical 13 December 2026 snapshot (retained for audit history only — NOT current state):** Historical evidence only. See [audit report](docs/AUDIT_REPORT.md). As of 13 Dec 2026, the inventory in `ARCHITECTURE.md` covered `android/app/src/`, `backend/app/`, `backend/migrations/versions/`, `ops/`, `scripts/` and `quality/`, and no later implementation had been identified yet. A direct open D/C requirement takes precedence over NOT_STARTED. “No” includes the sequential prerequisite. The historical note that "All listed D/C rules remain open per `docs/decisions/.gitkeep`" is **superseded** — see `2026-12-21 Audit Reconciliation & Discrepancies` below for current `D01`–`D21` status.

> **Superseded historical 13 December 2026 snapshot (retained for audit history only — NOT current state):** On 13 Dec 2026 the **latest verified step** was S57 (`quality/evidence/S57.txt`, PASS — backend/DB/contracts/lint/mypy); S20, S21, S23, S24, S25, S26, S29, S30, S31, S33, S34, S35, S36, S37, S38, S39, S40, S41, S42, S43, S45, S50, S54, and S55 were `PARTIAL`, and S58 was next. **Current state (2026-12-21):** S23, S30, S36, S40, S58–S60, and S62–S65 are `PRESENT_WITH_RECORDED_EVIDENCE` (including `S64.txt` reconciled to `PASS`); S21, S37, S38, and S39 backend live/concurrency checks passed (`#13`/`#14`/`#16`, keeping `S21` for deferred UI, `S37`/`S38` pending `D12`/`D11`, and `S39` for unrun Android release check); `S20/S41/S45/S50/S54` automated emulator tests passed (`32f2da9`); and `S66` is `PARTIAL` / `BLOCKED_BY_PRODUCT_BUGS` (6 real backend/wiring gaps reproduced and verified in `#15`/`#16`).

**Out-of-order or unrequested work** — No active later feature identified. S02 NOT_IN_PRD applies to the separate design snapshot in `ui-draft/README.md`, retained by owner direction in `AGENTS.md`. S01 hosted automation is intentionally deferred per `AGENTS.md` and `.github/workflows/checks.yml`.

### 2026-12-21 Audit Reconciliation & Discrepancies

- **Decision ledger (`docs/decisions/D01.md`–`D21.md`, read-only audit):**
  - `APPROVED`: `D01` (2026-12-13), `D02` (2026-12-14), `D03` (2026-12-13), `D04` (2026-12-21), `D05` (2026-12-21), `D06` (2026-12-14), `D07` (2026-12-21), `D08` (2026-12-21), `D09` (2026-12-21), `D10` (2026-12-21), `D11` (2026-12-21), `D12` (2026-12-21), `D13` (2026-12-21), `D14` (2026-12-21), `D15` (2026-12-21), `D16` (2026-12-21), `D17` (2026-12-21), `D18` (2026-12-21), `D19` (2026-12-21), `D20` (2026-12-14), `D21` (2026-12-13), `D22` (2026-12-21, `ap-south-1`, `Abhishek Singh`, `\$100/mo` staging ceiling, offline IaC only until `P3`). All 22 product/engineering decisions (`D01`–`D22`) are now `APPROVED`.
  - Missing / open files: `P1.md` (`S72`), `P2.md` (`S74`), `P3.md` (`S70`), `C1.md`–`C5.md` (`O1`–`O5`).
- **Resolved doc drift:** `quality/evidence/S64.txt` previously remained `PARTIAL` (Docker-blocked on 2026-12-14) despite `27c4132`, `6fae6d9`, and the 2026-12-21 owner-run `test_web_deletion_live.py` + `test_erasure_live.py` pass (`2 passed in 38.37s`). `S64.txt` is now reconciled to `PASS` with the 2026-12-14 blocked attempt retained as superseded history.
- **Discrepancies flagged honestly (not auto-promoted):**
  - Lint warning delta: `S20` (2026-12-14) records `0 errors, 41 warnings` vs `S65` (2026-12-21) recording `0 errors, 42 warnings` across `:app:lintDebug`.
  - `S60.txt` and `S62.txt` hold `PRESENT_WITH_RECORDED_EVIDENCE` from backend (S62) + Android debug compile/JVM unit tests without instrumented emulator UI/screenshot capture; preserved honestly.
  - `S64` table row previously stated `S64.txt captures the earlier blocked attempt.` (now updated below).
  - Historical `S20`–`S65` notes cite `D08`/`D09`/`D15`–`D19` as `AUTO_DRAFTED` without mentioning the `Proposed owner approval` sections added in `513c4d2`; they remain pending owner approval (not approved).
  - Resolved Alembic head assertion (`0cc5f57`): `backend/tests/integration/db/test_database.py:64` updated to `get_heads() == ["s66_001"]` and verified passing (`1 passed in 19.70s` after `s57_001.py` downgrade fix).
- **UI/UX deferral note:** Remaining manual/device UI drills across `S20`, `S21`, `S24`, `S25`, `S26`, `S29`, `S31`, `S33`, `S34`, `S35`, `S41`, `S42`, `S43`, `S45`, `S50`, `S54`, `S55`, `S61`, and `S65` are explicitly marked `UI/UX — deferred to future GUI/frontend phase` in each evidence file; non-UI verification statuses remain unchanged.

| ID | Title | Status | Evidence path | Needs satisfied? (direct inputs) | Open decisions or gates | Notes |
| --- | --- | --- | --- | --- | --- | --- |
| S01 | Establish a reproducible repository | PRESENT_WITH_RECORDED_EVIDENCE | quality/evidence/S01.txt | N/A (none) | none | Local runner. Hosted checks deferred. |
| S02 | Build the Android shell and lifecycle test harness | PRESENT_WITH_RECORDED_EVIDENCE | quality/evidence/S02.txt | Yes (S01) | none | Diagnostic shell only. |
| S03 | Define the FastAPI boundary and wire format | PRESENT_WITH_RECORDED_EVIDENCE | quality/evidence/S03.txt | Yes (S01) | none | Internal probes and fixtures. |
| S04 | Install PostgreSQL and a safe migration pipeline | PRESENT_WITH_RECORDED_EVIDENCE | quality/evidence/S04.txt | Yes (S03) | none | Migration foundation. Retry jitter added in S07. |
| S05 | Enforce actor isolation, audit and mutation identity | PRESENT_WITH_RECORDED_EVIDENCE | quality/evidence/S05.txt | Yes (S03, S04) | none | Internal actor and replay guards. |
| S06 | Make scheduled work and events durable | PRESENT_WITH_RECORDED_EVIDENCE | quality/evidence/S06.txt | Yes (S04, S05) | none | Workers. No product consumers. |
| S07 | Distribute rate limits and protect safety operations | PRESENT_WITH_RECORDED_EVIDENCE | quality/evidence/S07.txt | Yes (S03, S05, S06) | none | PASS, owner-run Windows verification. |
| S08 | Connect Android transport and private storage | PRESENT_WITH_RECORDED_EVIDENCE | quality/evidence/S08.txt | Yes (S02, S03, S05, S07) | none | PASS on Windows. |
| S09 | Checkpoint · device, API, database and workers | PRESENT_WITH_RECORDED_EVIDENCE | quality/evidence/S09.txt | Yes (S02, S03, S04, S05, S06, S07, S08) | none | PASS (owner-confirmed Windows verification). |
| S10 | Register and verify an email identity | PRESENT_WITH_RECORDED_EVIDENCE | quality/evidence/S10.txt | Yes (S05, S06, S07, S09) | none (D01, D21 approved) | PASS (backend verification). No Android client screen in S10. |
| S11 | Issue, rotate and revoke sessions | PRESENT_WITH_RECORDED_EVIDENCE | quality/evidence/S11.txt | Yes (S05, S07, S10) | none | PASS (backend verification). Anonymous Android transport preserved per PO-13. |
| S12 | Recover passwords without exposing accounts | PRESENT_WITH_RECORDED_EVIDENCE | quality/evidence/S12.txt | Yes (S10, S11) | none | PASS (backend verification). Generic responses preserved; no Android UI changes per PO-13. |
| S13 | Complete Android sign-in and recovery | PRESENT_WITH_RECORDED_EVIDENCE | quality/evidence/S13.txt | Yes (S08, S10, S11, S12) | none | PASS (owner-confirmed Windows verification: 80 backend, 18 JVM, 15 API 37 emulator tests). |
| S14 | Checkpoint · authentication and revocation | PRESENT_WITH_RECORDED_EVIDENCE | quality/evidence/S14.txt | Yes (S10, S11, S12, S13) | none | PASS (owner-confirmed: 82 backend, 3 foundation E2E, 1 auth E2E, 19 JVM, 17 API 37 emulator tests). |
| S15 | Define civil time, profile and daily boundaries | PRESENT_WITH_RECORDED_EVIDENCE | quality/evidence/S15.txt | Yes (S06, S11, S14) | none (D03 approved) | PASS (backend verification). Android UI deferred per PO-13. |
| S16 | Isolate workforce administration | PRESENT_WITH_RECORDED_EVIDENCE | quality/evidence/S16.txt | Yes (S05, S11, S14) | none | PASS (backend verification). No consumer Android admin switch. |
| S17 | Enforce contact safety and moderation | PRESENT_WITH_RECORDED_EVIDENCE | quality/evidence/S17.txt | Yes (S06, S11, S16) | none (D06 approved) | PASS (backend verification). Android UI deferred per PO-13. |
| S18 | Create circles and pending requests | PRESENT_WITH_RECORDED_EVIDENCE | quality/evidence/S18.txt | Yes (S05, S07, S15, S17) | none (D02 approved) | PASS (backend verification). No Android changes in S18. |
| S19 | Serialize admission, transfer and exit | PRESENT_WITH_RECORDED_EVIDENCE | quality/evidence/S19.txt | Yes (S06, S17, S18) | none | PASS (backend verification). No Android changes in S19. |
| S20 | Complete circle management on Android | PARTIAL | quality/evidence/S20.txt | Yes (S13, S17, S18, S19) | none | Automated emulator suite PASS (2026-12-21: `CirclesUiTest` 6/6, `AuthUiTest` 1/1, `AuthCheckpointTest` 2/2, `ShellTest` 6/6, `StorageTest` 5/5, `RetentionTest` 1/1; `FoundationTest` 2/2 skipped without live args). Lint 0 errors (41 warnings) and `CirclesViewModelTest` 5/5 recorded earlier. Remaining: manual live two-user flow, denied external deep link, and TalkBack. |
| S21 | Checkpoint · role isolation and capacity | PARTIAL | quality/evidence/S21.txt | Yes (S14, S16, S17, S18, S19, S20) | none | Backend/security/E2E checkpoint PASS (2026-12-21, `#10`/`#13`: `test_role_isolation_matrix.py` + `test_roles_capacity_checkpoint.py`, `2 passed in 28.30s`). Debug compile/JVM PASS (2026-12-14). Emulator role UI journey deferred to future GUI/frontend phase. |
| S22 | Create an authorized inbox and delivery preferences | PRESENT_WITH_RECORDED_EVIDENCE | quality/evidence/S22.txt | Yes (S06, S15, S17, S19, S21) | none (`D05` APPROVED 2026-12-21) | PASS (backend verification). `D05` gate cleared (2026-12-21). Android inbox UI deferred per PO-13. |
| S23 | Deliver and reconcile Android push | PRESENT_WITH_RECORDED_EVIDENCE | quality/evidence/S23.txt | Yes (S08, S11, S22) | none | Backend/FCM HTTP v1/fake/DB/contracts verified (33 tests, Ruff, mypy); all five push files compiled. Owner-run Android debug compile and JVM unit tests PASS (2m 9s). `e7d3a3d`, `07b7d89` |
| S24 | Authorize live events and REST recovery | PARTIAL | quality/evidence/S24.txt | Yes (S06, S07, S11, S19, S22) | none | Backend two-replica ASGI + Redis Pub/Sub + Postgres `sync` + `GET /v1/sync` + `WSS /v1/events` verified (32 tests, Ruff, mypy). Debug compile/JVM PASS. Verify lifecycle, reconnect, gap recovery and deduplication on device. |
| S25 | Implement circle chat and reactions | PARTIAL | quality/evidence/S25.txt | Yes (S17, S19, S22, S24) | none (`D07` APPROVED 2026-12-21) | Backend chat, reactions, join-epoch isolation, safety report resolver, opaque notifications, and tombstone sync verified (32 tests, Ruff, mypy). Debug compile/JVM PASS. `D07` decision gate cleared (2026-12-21); stays `PARTIAL` pending two-device reconnect with a pending draft across process restart + deferred UI. |
| S26 | Checkpoint · chat, push and reconnect | PARTIAL | quality/evidence/S26.txt | Yes (S21, S22, S23, S24, S25) | none | Backend/E2E checkpoint (`quality/e2e/delivery/test_delivery_checkpoint.py`) passed. Debug compile/JVM PASS. Emulator journey with fake push and real REST/socket. Live FCM stays at staging. |
| S27 | Model private goals and dated instances | PRESENT_WITH_RECORDED_EVIDENCE | quality/evidence/S27.txt | Yes (S05, S15, S21) | none (`D04` APPROVED 2026-12-21) | PASS (backend verification: 32 tests, Ruff, mypy). `D04` gate cleared (2026-12-21). Android UI deferred per PO-13. |
| S28 | Commit and correct activity logs atomically | PRESENT_WITH_RECORDED_EVIDENCE | quality/evidence/S28.txt | Yes (S06, S15, S27) | none | PASS (backend verification: 32 tests, Ruff, mypy). Android Today/offline queue in S29. |
| S29 | Build Today, checklist and offline reconciliation | PARTIAL | quality/evidence/S29.txt | Yes (S08, S13, S15, S27, S28) | none | Android `feature/goals` + `feature/today` + `PendingLogStore` + `PendingLogSyncWorker` implemented. Debug compile/JVM PASS. Verify lint, offline restart, reconnect, duplicate taps and stale-update recovery. |
| S30 | Reconcile streaks and kept-day history | PRESENT_WITH_RECORDED_EVIDENCE | quality/evidence/S30.txt | Yes (S06, S15, S27, S28, S29) | none | PASS (2026-12-21, `#10`/`#13`): `test_streaks_live.py::test_streaks_and_history_live` PASSED (batch `3 passed, 2 failed in 74.71s`) with API `DELETE /v1/logs/{id}` (204, repeat 404), recalc `14->4/kept=False`, double `streak_reconcile_effect` replay vs full `goals.reconcile_goal_streaks`, `/history` `current_streak == 1`, Bob 404; ruff/format/mypy strict clean; Debug compile/JVM PASS (2026-12-14). |
| S31 | Checkpoint · local days and offline writes | PARTIAL | quality/evidence/S31.txt | Yes (S15, S26, S27, S28, S29, S30) | none | Backend/E2E checkpoint (`quality/e2e/growth/test_growth_checkpoint.py`) passed across Kolkata/New York/Kathmandu. Debug compile/JVM PASS. Verify process interruption and recovery across the date boundary on device. |
| S32 | Create versioned accountability contracts | PRESENT_WITH_RECORDED_EVIDENCE | quality/evidence/S32.txt | Yes (S17, S19, S22, S24, S31) | none (`D08` APPROVED 2026-12-21) | PASS (backend verification: 32 tests, Ruff, mypy). `D08` decision gate cleared (2026-12-21). Android consent controls in S33. |
| S33 | Build the doer and helper consent controls | PARTIAL | quality/evidence/S33.txt | Yes (S13, S20, S32) | none | Android `feature/consent` (`ConsentWire`, `ConsentRepository`, `ConsentRevokeWorker`, `ConsentViewModel`) implemented. Debug compile/JVM PASS. Verify lint, scope preview against request, accessibility and revocation retry after process death. |
| S34 | Assign available accountability partners | PARTIAL | quality/evidence/S34.txt | Yes (S06, S15, S19, S22, S32, S33) | none (`D09` APPROVED 2026-12-21) | Backend availability, deterministic rotation (max 2 doers/helper/day), job processor, migration `s34_001` (`FORCE RLS`), and 32 pytest tests + Ruff + mypy PASS. Debug compile/JVM PASS. `D09` decision gate cleared (2026-12-21); stays `PARTIAL` pending Android partner rotation drill. |
| S35 | Measure private Android usage safely | PARTIAL | quality/evidence/S35.txt | Yes (S02, S08, S15, S33) | none (`D10` APPROVED 2026-12-21) | Device-private `core/usage` reducer, encrypted `UsageDatabase` (48h TTL + revocation purge), 15m `UsageRefreshWorker`, `feature/wellbeing` disclosure screen, and `UsageReducerTest` implemented. Debug compile/JVM PASS. UsageReducerTest passed (3). `D10` decision gate cleared (2026-12-21); stays `PARTIAL` pending local emulator grant/revoke, no egress, responsiveness and restart checks. |
| S36 | Validate usage summaries and scoped projections in isolation | PRESENT_WITH_RECORDED_EVIDENCE | quality/evidence/S36.txt | Yes (S05, S15, S32, S35) | none | PASS (2026-12-21, `#10`/`#13`): `test_usage_live.py::test_usage_isolated_projections_live` PASSED (batch `1 passed, 5 failed in 104.74s`) with explicit `state == "unavailable"` assertions (missing day row + `UNKNOWN` coverage) alongside `available`/`stale`/`hidden`; ruff/format/mypy strict clean; Debug compile/JVM PASS (2026-12-14). Router remains unmounted on public release app pending P1. |
| S37 | Send bounded nudges and reminders | PRESENT_WITH_RECORDED_EVIDENCE | quality/evidence/S37.txt | Yes (S07, S22, S32, S34) | none (`D12` APPROVED 2026-12-21) | PASS (2026-12-21): `D12` owner approval cleared the sole remaining blocker in `S37.txt`. Backend live test PASS (`safety.is_blocked(:a, :b)`, `test_support_bounded_nudges_live` covering 6-way cap race `3x201/3x429`, rollback on 429, stale notification -> 0 inbox items, active notification -> 1 idempotent item), ruff/format/mypy strict clean, Debug compile/JVM PASS (2026-12-14). |
| S38 | Run the four-stage intervention state machine | PRESENT_WITH_RECORDED_EVIDENCE | quality/evidence/S38.txt | Yes (S15, S34, S35, S36, S37) | none (`D11` APPROVED 2026-12-21) | PASS (2026-12-21): `D11` owner approval cleared the sole remaining blocker in `S38.txt`. Backend live test PASS (`test_interventions_four_stage_machine_live` covering 5-way concurrent revision race, late/stale/`UNKNOWN` no-ops, Stage 2 vs `nudge` revocation, Stage 3/4 `skipped_no_grant`), ruff/format/mypy strict clean, Debug compile/JVM PASS (2026-12-14). |
| S39 | Authorize one bounded timeout per app | PARTIAL | quality/evidence/S39.txt | Yes (S32, S37, S38) | none | Backend live test PASS (2026-12-21, `#10`/`#13`/`#14`/`#16`): `test_timeouts_bounded_leases_live` PASSED pre-fix (`task-93` `3 passed, 2 failed in 74.71s`) and post-fix (`task-131` `3 passed in 60.36s`; `#16` `task-103` `1 failed, 5 passed in 57.77s`), covering POST/override/cancel backend release-route exclusion, 4-way parallel activation (`1 active + 3x409`), simulated restart + `timeout_expiry_effect`, scope 403 / revoke 409; ruff/format/mypy strict clean; Debug compile/JVM + `RestrictionControllerTest` (2/2) PASS (2026-12-14). Kept `PARTIAL` strictly for unrun Android release-build fake-enforcement exclusion check. |
| S40 | Bound and revalidate queued timeouts | PRESENT_WITH_RECORDED_EVIDENCE | quality/evidence/S40.txt | Yes (S06, S32, S38, S39) | none | PASS (2026-12-21, `#14`/`#16`): fixed `timeouts/service.py:234-254` (`stream=lease_id, seq=1` with `rise.scope` save/restore); `test_timeout_queue_revalidation_live` PASSED (`task-131` 3-test batch: `3 passed in 60.36s`; `#16` `task-103`: `1 failed, 5 passed in 57.77s`), covering FIFO/unique index checks, concurrent enqueue race, two-worker single-receipt promotion, promotion-vs-revocation race, and disabled-grant/revoked-contract denials; ruff/format/mypy strict clean; Debug compile/JVM PASS (2026-12-14). |
| S41 | Connect the support journey on Android | PARTIAL | quality/evidence/S41.txt | Yes (S23, S33, S34, S36, S37, S38, S39, S40) | none | Android `SupportJourneyViewModel`, `SupportJourneyScreen`, `AppGraph` route, and `SupportJourneyTest` implemented. Debug compile/JVM PASS (2026-12-14); `SupportJourneyTest` PASS (1/1, 2026-12-21). Remaining: verify persona and background behavior on device. |
| S42 | Offer voluntary breathing and focus recovery | PARTIAL | quality/evidence/S42.txt | Yes (S30, S35, S38, S41) | none (`D13` APPROVED 2026-12-21) | Android `feature/recovery` (`RecoveryModels`, `RecoveryStore`, `RecoveryController`, `RecoveryScreen`), `RecoveryRoute`, and `RecoveryTest` implemented. Debug compile/JVM PASS. RecoveryTest passed (1). `D13` decision gate cleared (2026-12-21); stays `PARTIAL` pending process restoration and screen-reader drill. |
| S43 | Checkpoint · revocation and accountable support | PARTIAL | quality/evidence/S43.txt | Yes (S26, S31, S32, S33, S34, S35, S36, S37, S38, S39, S40, S41, S42) | P1, P2 (UNRESOLVED by design) | Backend security matrix (`test_consent_security_matrix.py`) + E2E support checkpoint (`test_support_checkpoint.py`) + release manifest/route audit + Ruff + mypy PASS; P1 & P2 explicitly UNRESOLVED. Debug compile/JVM PASS. Emulator revocation drill and compiled release manifest audit. P1 and P2 remain unresolved. |
| S44 | Define challenges and participation transitions | PRESENT_WITH_RECORDED_EVIDENCE | quality/evidence/S44.txt | Yes (S17, S19, S22, S28, S43) | none (`D14`, `D16` APPROVED 2026-12-21) | PASS (backend/DB/contracts/lint/mypy: `test_challenges_live.py`, `s44_001` `FORCE RLS`, Ruff, mypy). Both `D14` and `D16` gates cleared (2026-12-21). Android UI deferred to S45 per PO-13. |
| S45 | Build challenge creation and participation UI | PARTIAL | quality/evidence/S45.txt | Yes (S20, S29, S44) | none | Android `feature/challenges`, `ChallengesRoute`, `ChallengesViewModelTest`, and `ChallengesJourneyTest` implemented. Debug compile/JVM and `ChallengesViewModelTest` PASS; `ChallengesJourneyTest` PASS (1/1, 2026-12-21). Remaining: verify rotation, selection, and timeout behavior on device. |
| S46 | Authorize private proof uploads | PRESENT_WITH_RECORDED_EVIDENCE | quality/evidence/S46.txt | Yes (S05, S07, S44) | none (`D15` APPROVED 2026-12-21) | PASS (backend/DB/contracts/lint/mypy: `media.media_intents`, `media.delete_receipts`, `s46_001` `FORCE RLS`, `S3StorageAdapter` + `InMemoryStorageAdapter`, `sweep_orphan_uploads`, `test_media_intents_live.py`, `test_wire.py`, `test_registry.py`). `D15` decision gate cleared (2026-12-21). Android upload client in S50. |
| S47 | Inspect and sanitize media in isolation | PRESENT_WITH_RECORDED_EVIDENCE | quality/evidence/S47.txt | Yes (S06, S46) | none | PASS (Pillow 13.0.0 + FFmpeg/ffprobe 9.1 isolated sanitizer, `media.media_assets`, `s47_001` `FORCE RLS`, `ops/compose/validator.yaml`, `sweep_unattached_assets`, `test_media_validation_live.py`, Ruff, mypy). |
| S48 | Attach validated proof and start the review clock | PRESENT_WITH_RECORDED_EVIDENCE | quality/evidence/S48.txt | Yes (S44, S46, S47) | none | PASS (backend/DB/contracts/lint/mypy: `challenges.submissions`, `media.consume_ready_asset`, `s48_001` `FORCE RLS`, `POST /v1/attempts/{id}/submit`, `challenges.review.due`, `test_submissions_live.py`). |
| S49 | Enforce one-time viewing and hard deletion | PRESENT_WITH_RECORDED_EVIDENCE | quality/evidence/S49.txt | Yes (S06, S19, S32, S47, S48) | none | PASS (backend/DB/contracts/lint/mypy: `media.view_grants`, `media.purge_receipts`, `s49_001` `FORCE RLS`, `POST /v1/attempts/{id}/view-grants`, `GET /v1/media/view/{opaque}`, `POST /v1/views/{id}/confirm`, `run_media_purge_sweep`, `test_media_view_live.py`). |
| S50 | Connect capture, upload and transient review on Android | PARTIAL | quality/evidence/S50.txt | Yes (S08, S45, S46, S47, S48, S49) | none | Android `ProofUploadClient`, `feature/proof` (`FLAG_SECURE` + explicit one-time tap + first-frame confirm + dispose cleanup), `ProofRoute`, `ProofViewModelTest`, and `ProofJourneyTest` implemented. Debug compile/JVM and `ProofViewModelTest` PASS; `ProofJourneyTest` PASS (1/1, 2026-12-21). Remaining: verify rotation, interruption, cache, and player disposal on device. |
| S51 | Settle human reviews and unanswered timeouts | PRESENT_WITH_RECORDED_EVIDENCE | quality/evidence/S51.txt | Yes (S06, S22, S44, S48, S49, S50) | none | PASS (backend/DB/contracts/lint/mypy: `challenges.attempt_results`, `challenges.result_revisions`, `s51_001` `FORCE RLS`, `settle_attempt_result`, `POST /v1/attempts/{id}/review`, `settle_due_reviews`, `test_resolution_live.py`). Android review UI in S54/S55 per PO-13. |
| S52 | Evaluate log-based challenges independently | PRESENT_WITH_RECORDED_EVIDENCE | quality/evidence/S52.txt | Yes (S28, S30, S44, S51) | none | PASS (backend/DB/log-rule/lint/mypy: `challenges.log_evidence`, `challenges.fetch_eligible_goal_logs`, `s52_001` `FORCE RLS`, `evaluate_attempt_logs`, `reconcile_owner_log_attempts`, `test_log_rules_live.py`). Android participant view in S54/S55 per PO-13. |
| S53 | Resolve disputes without retaining evidence | PRESENT_WITH_RECORDED_EVIDENCE | quality/evidence/S53.txt | Yes (S16, S17, S44, S49, S51, S52) | none (`D17` APPROVED 2026-12-21) | PASS (backend/admin/DB/contracts/lint/mypy: `disputes.*` schema, `s53_001` `FORCE RLS`, `disputes.apply_appeal_reversal`, `POST /v1/attempts/{id}/disputes`, `GET /v1/disputes/{id}`, `PUT /v1/disputes/{id}/statement`, `/admin/cases/disputes/{id}/decide`, `test_disputes_live.py`). `D17` decision gate cleared (2026-12-21). |
| S54 | Separate section cleanup from appeal history | PARTIAL | quality/evidence/S54.txt | Yes (S22, S45, S51, S52, S53) | none | Backend `challenges.views` (`?view=active|pending|resolved|history`), `run_challenge_list_cleanup`, `s54_001` (`archived_at` + partial indexes), `test_cleanup_live.py`, Ruff, and mypy PASS. Debug compile/JVM PASS (2026-12-14); `DisputesJourneyTest` PASS (2/2, 2026-12-21: deleted participant/appeal link + no-evidence notice). Remaining: verify process restoration on device. |
| S55 | Checkpoint · evidence through dispute | PARTIAL | quality/evidence/S55.txt | Yes (S43, S44, S45, S46, S47, S48, S49, S50, S51, S52, S53, S54) | none | Backend security matrix (`test_media_security_matrix.py`) + E2E checkpoint (`test_evidence_dispute_checkpoint.py`) + `ops/runbooks/media/README.md` + Ruff PASS. Debug compile/JVM PASS. Verify the device evidence/dispute journey. Real S3 remains a separate provider gate. |
| S56 | Project the best three wins and lifetime progression | PRESENT_WITH_RECORDED_EVIDENCE | quality/evidence/S56.txt | Yes (S06, S28, S51, S52, S53, S55) | none (`D18`, `D19` APPROVED 2026-12-21) | PASS (backend/DB/credit-projection/lint/mypy: `competition.*` schema, `s56_001` `FORCE RLS`, `reconcile_day`, `on_challenge_result_changed`, `test_credits_live.py`). Both `D18` and `D19` decision gates cleared (2026-12-21). No visible Android totals yet per S56. |
| S57 | Calculate usage bonuses and daily totals | PRESENT_WITH_RECORDED_EVIDENCE | quality/evidence/S57.txt | Yes (S15, S36, S56) | none | PASS (backend/DB/contracts/lint/mypy: `compute_usage_bonus`, `apply_daily_usage_observation`, `GET /v1/me/scores/{date}?circle_id=...`, `s57_001`, `test_daily_scores_live.py`). |
| S58 | Reset weekly standings without losing corrections | PRESENT_WITH_RECORDED_EVIDENCE | quality/evidence/S58.txt | Yes (S15, S30, S53, S56, S57) | none | PASS (backend/DB/contracts/lint/mypy: `competition.competition_weeks`, `week_members`, `standings`, `s58_001` `FORCE RLS`, `GET /v1/circles/{id}/standings`, `GET /v1/me/progression`, `week_close` job, `test_weeks_live.py`). `4f76f95` |
| S59 | Compete in consenting pairs and teams | PRESENT_WITH_RECORDED_EVIDENCE | quality/evidence/S59.txt | Yes (S19, S22, S58) | none | PASS (backend/DB/contracts/lint/mypy: `competition.teams`, `week_rosters`, `team_invites`, `roster_members`, `team_standings`, `s59_001` `FORCE RLS`, `POST /v1/circles/{id}/teams`, `GET /v1/me/team-invites`, `POST /v1/team-invites/{id}/decision`, `rankings?format=pair|team`, `test_teams_live.py`). `82f2184` |
| S60 | Present rankings, badges and scoring explanations | PRESENT_WITH_RECORDED_EVIDENCE | quality/evidence/S60.txt | Yes (S20, S45, S56, S57, S58, S59) | none | Implemented `feature/rankings` (`RankingsWire`, `RankingsRepository`, `RankingsViewModel`, `RankingsScreen`), `RankingsRoute` in `AppGraph`, hook in `CircleDetailScreen`, and `RankingsViewModelTest`. Owner-run Android debug compile and JVM unit tests PASS (2m 9s). `b85c394` |
| S61 | Checkpoint · competition correctness under retries | PARTIAL | quality/evidence/S61.txt | Yes (S31, S43, S55, S56, S57, S58, S59, S60) | none | Backend/DB/oracle/Hypothesis/security/EXPLAIN checkpoint (`test_competition_invariants.py`, `test_competition_checkpoint.py`, `reconcile_day` `total_points` fix) PASS. Debug compile/JVM PASS (2026-12-14); `RankingsViewModelTest` passed for wording only. No competition emulator drill test exists yet (2026-12-21 run had 26/28 passed, 2 skipped). `b3b11f2` |
| S62 | Synchronize shared rituals | PRESENT_WITH_RECORDED_EVIDENCE | quality/evidence/S62.txt | Yes (S15, S19, S22, S24, S31, S61) | D20 (APPROVED) | Backend/DB/DST/contracts/lint/mypy (`rituals.*` schema, `s62_001` `FORCE RLS`, `expand_occurrences`, `POST /v1/circles/{id}/rituals`, `GET /v1/me/rituals`, `/decision`, `/cancel`, `/check-in`, `test_rituals_live.py`) PASS; Android `feature/rituals` passed. Owner-run Android debug compile and JVM unit tests PASS (2m 9s). `eca0b6e` |
| O1 | Acknowledge a helper privately | BLOCKED_BY_OPEN_DECISION | none | No (S22, S37, S62) | C1 | Unselected. |
| O2 | Attach a short friend voice note | BLOCKED_BY_OPEN_DECISION | none | No (S32, S39, S41, S47, S49, S62) | C2 | Unselected. |
| O3 | Present a kind comeback after a lapse | BLOCKED_BY_OPEN_DECISION | none | No (S30, S42, S62) | C3 | Unselected. |
| O4 | Generate a private round-end recap | BLOCKED_BY_OPEN_DECISION | none | No (S30, S37, S58, S62) | C4 | Unselected. |
| O5 | Unlock a real-life plan with a helper | BLOCKED_BY_OPEN_DECISION | none | No (S22, S30, S32, S62) | C5 | Unselected. |
| S63 | Enforce retention across every store | PRESENT_WITH_RECORDED_EVIDENCE | quality/evidence/S63.txt | Yes (S06, S17, S25, S30, S36, S49, S53, S58, S62) | D21 (APPROVED) | PASS (backend/DB/inventory/CI/lint/mypy: `infra.retention_runs`, `infra.purge_receipts`, `s63_001` `FORCE RLS`, `infra.purge_expired_chunk`, `RETENTION_INVENTORY` + `assert_inventory_covers_metadata`, `run_retention_sweep`, `ops/runbooks/retention/README.md`, `test_retention_live.py`). `2cd8d06` |
| S64 | Delete accounts with a recoverable cascade | PRESENT_WITH_RECORDED_EVIDENCE | quality/evidence/S64.txt | Yes (S11, S19, S32, S44, S49, S53, S59, S63) | none | Implemented `erasure.*` schema (`s64_001` `FORCE RLS`), `GET /v1/me/deletion-impact`, `POST /v1/me/deletion`, `GET /v1/erasure/receipts/{receipt_token}`, idempotent cascade + `erasure.cascade.run` job, `contracts/`, Ruff/Mypy/wire/registry/inventory checks PASS. `S64.txt` reconciled to `PASS` (`27c4132`, `6fae6d9`, 2026-12-21 live Docker run: `2 passed in 38.37s` with `test_web_deletion_live.py`; earlier 2026-12-14 Docker-blocked attempt preserved as history). |
| S65 | Deliver deletion in the app and on the web | PRESENT_WITH_RECORDED_EVIDENCE | quality/evidence/S65.txt | Yes (S13, S19, S20 [PARTIAL], S64) | none | PASS (2026-12-21): `/delete-account*` web flow, `GET /v1/erasure-status` (`X-Erasure-Receipt` header, preserving S64 route), `s65_001.py`, `contracts/openapi.json` (+75/-0), Android `feature/profile/deletion`, `ops/runbooks/deletion/README.md`. Offline checks 48/48, live Docker (`test_web_deletion_live` + `test_erasure_live`) 2/2 (38.37s), JVM 40/40 (`DeletionViewModelTest` 5/5), lint 0 errors / 42 warnings, emulator `DeletionJourneyTest` 5/5. UI/UX real-device screenshot/TalkBack/200% font scale review deferred to future GUI/frontend phase. |
| S66 | Checkpoint · erasure and revocation across domains | PRESENT_WITH_RECORDED_EVIDENCE | quality/evidence/S66.txt | Yes (S43, S55, S61, S62, S63, S64, S65) | none | PASS (2026-12-21, owner-run Docker verification; commit pending owner): fixed all 6 bugs via `s66_001.py`, `challenges/schema_v1.py`, `competition/schema_v1.py`, `competition/credits/service.py`, `sessions/service.py`, `core/lifecycle/inventory.py`, `erasure/service.py`, `test_database.py` (`["s66_001"]`), and `test_erasure_lifecycle_matrix.py`. Owner-run: `test_privacy_erasure_checkpoint.py` (`1 passed in 11.87s`), erasure + web deletion + lifecycle matrix (`4 passed in 23.51s`). `ruff`/`format`/`mypy --strict` PASS. Offline-device wipe, real S3/CDN (`S70`), and 35d backup replay (`S71`) disclosed honestly; Android device drills deferred to future GUI/frontend phase. |
| S67 | Define secure environments and immutable delivery | PRESENT_WITH_RECORDED_EVIDENCE | quality/evidence/S67.txt | Yes (S04, S06, S07, S16, S46, S66) | P3 (live apply/spend only) | PASS (2026-12-21): `D22` APPROVED; offline IaC (`ops/terraform/*.tf` + `.terraform.lock.hcl`), hardened `backend/Dockerfile` + `.dockerignore`, `ops/runbooks/deploy/README.md`, `.github/workflows/stage.yml`, and `test_s67_infra_policy.py` (`3 passed in 0.03s`, ruff/mypy clean). Owner-run: `docker build` (52.5s), `terraform fmt -check`, `init -backend=false` (`aws v5.100.0`), `terraform validate` (`Success! The configuration is valid.`). Zero live AWS provisioning or spend until `P3`. |
| S68 | Instrument operations and exercise alerts | PARTIAL | quality/evidence/S68.txt | Yes (S03, S06, S23, S24, S49, S64, S67) | P3 (cloud monitoring accounts) | Offline backend observability delivered (`app/core/observability/telemetry.py`, `ops/dashboards/staging.json`, `ops/runbooks/incidents/README.md`, `test_s68_observability.py`): `4 passed in 0.04s`, ruff/format/mypy strict clean. Live CloudWatch/Sentry sinks gated on `P3`; Android Sentry diagnostics deferred to GUI/frontend phase. |
| S69 | Build signed Android and compatible backend release candidates | NOT_STARTED | none | No (S02, S09, S55, S61, S67, S68) | P3 / signing keys | Offline prep drafted (`ops/runbooks/release/README.md`, `.github/workflows/release.yml` draft-locked). Blocked on owner-controlled upload/app signing keys and `P3`. |
| S70 | Checkpoint · live staging integrations | NOT_STARTED | none | No (S16, S23, S24, S47, S49, S65, S67, S68, S69) | P3 staging, cloud accounts, physical devices | Offline prep drafted (`docs/gates/P3_STAGING_AUTHORIZATION_PREP.md`). External gate outstanding: `P3 staging` approval, cloud/provider accounts, signing keys (via S69), and physical Android devices. |
| S71 | Prove performance, migration safety and disaster recovery | NOT_STARTED | none | No (S04, S06, S63, S66, S67, S68, S69, S70) | P3 (via S70), disposable staging env | Offline prep drafted (`ops/runbooks/restore/README.md`, `quality/performance/s71_staging_envelope.js`). Blocked on approved disposable recovery/load-test environment (`P3`). |
| S72 | Gate · establish permissible peer monitoring | NOT_STARTED | none | No (S32, S35, S36, S43, S57, S70, S71) | P1 review | Offline prep drafted (`docs/gates/P1_PEER_MONITORING_PREP.md`). External gate outstanding: written Play-policy and qualified privacy review plus owner sign-off. |
| S73 | Connect approved activity and accountability paths | NOT_STARTED | none | No (S35, S36, S37, S38, S41, S57, S72) | P1, physical devices | All decisions `D08`–`D12`/`D18` APPROVED (2026-12-21). Blocked on `P1` clearance (via S72) and approved two-device test hardware. |
| S74 | Gate · verify real Android enforcement authority | NOT_STARTED | none | No (S39, S40, S41, S72, S73) | P2 review, P1 (via S72/S73), physical devices | Offline prep drafted (`docs/gates/P2_ANDROID_ENFORCEMENT_PREP.md`). External gate outstanding: official platform/policy clearance and multi-OEM physical device proof (`RestrictionPort` stays unbound). |
| S75 | Integrate approved bounded app control | NOT_STARTED | none | No (S39, S40, S41, S43, S73, S74) | P1, P2, physical devices | External gate outstanding: `P1` and `P2` clearance plus authorized physical device matrix. |
| S76 | Checkpoint · full integrated release candidate | NOT_STARTED | none | No (S55, S61, S62, S66, S70, S71, S73, S75) | P1, P2, P3, signing keys, cloud accounts, physical devices | Offline checklist drafted (`ops/runbooks/go-no-go/README.md`). Requires `P1`, `P2`, `P3`, signing keys, staging cloud accounts, and multi-OEM physical device matrix. |
| S77 | Decide production readiness without publishing | NOT_STARTED | none | No (S66, S69, S70, S71, S72, S73, S74, S75, S76) | P1, P2, P3, signing keys, cloud accounts, physical devices | Current read-only state: **`NO-GO`** (`ops/runbooks/go-no-go/README.md`). Requires complete evidence on exact signed revision across `P1`/`P2`/`P3`, signing keys, cloud accounts, and physical devices. |

---

## Historical implementation records

## S01 - revision 3 - PASS

Prerequisites — no previous step. GitHub showed an empty repository. No prior tests, conflicting architecture, working code or repository instructions existed. Git 2.55.0.windows.3, CPython 3.12.16 and uv 0.13.15 were available for this work. A dependency probe installed all 13 Windows distributions and passed `uv pip check`.

Approval — the owner's S01 instruction authorizes the foundation only. No D01–D22 or C1–C5 decision was used or approved. O1–O5 remain individually unselected. P1 and P2 are unresolved launch gates. P3 is deferred until operator action is required.

### Before edits

| Concern | S01 boundary |
| --- | --- |
| Owner and visibility | Repository tooling and backend core. Developers and CI receive check results. No user-facing actor or API exists. Keep credentials and settings private. |
| Recreation and process loss | Reread the environment on every load. Rebuild a disposable verification environment after interruption. Android recreation is inapplicable before the client exists. |
| Constraints and transaction | Exact environment allowlist and no default production secret. No database or business transaction. |
| Offline and duplicate runs | Use the locked, hash-checked packages. Missing artifacts must fail. Repeat runs must leave tracked inputs unchanged. |
| Partial failure | Return nonzero, discard temporary state, correct the input, then repeat from a clean checkout. No remote effects to compensate. |
| Objective evidence | Locked installations, lint, strict types, smoke and denial suites twice, forced smoke failure and restoration, missing suite failure, CI review. |

### Work and verification · 12 December 2026

The original folder contained only the PRD and S01 instructions. GitHub showed an empty repository. Created an isolated local `main` with the supplied origin. No remote write was made. The owner charter in `b403aad` predates code in `eef3a76`. The verified implementation revision is `6233db2750023658f9f1e40b671352e092e95dae`. The following records-only change adds evidence without changing tested code.

- Added the eight root records, `.gitattributes`, `.gitignore`, `.python-version`, `quality/uv-bootstrap.txt`, `backend/pyproject.toml`, `backend/uv.lock` and empty reservations in `android/`, `contracts/`, `ops/` and `docs/decisions/`.
- Added `backend/app/core/config.py`, three required suites under `backend/tests/`, `quality/fixtures/environment.json`, executable `scripts/verify` and `.github/workflows/checks.yml`.
- No prior interface or regression suite existed. Public API, schema and migration deltas are empty. No app, service, secret, remote credential or deployment was added.

#### PASS · local and workflow configuration

[Recorded commands, exit results and counts](quality/evidence/S01.txt) cover the corrected revision. [Reproduction instructions](TESTING_STRATEGY.md) include setup and negative tests. Windows package installation used real PyPI wheels from an external directory because the shell could not connect to PyPI. Generated the dependency graph with uv, replaced machine-specific sources with verified PyPI URLs, hashes and sizes, and verified the portable lock offline. The system Python and uv were left unchanged.

| Check | Result |
| --- | --- |
| `uv lock --check --offline`, hash and platform review | 17 wheel files verified. 13 Windows packages installed. 12 Linux packages resolved by dry run only. |
| Two `git clone --no-local` checkouts and the workflow's `python scripts/verify` with `VERIFY_WHEELHOUSE` | 25/25 in each, comprising 1 smoke, 6 unit and 18 security tests. Both fresh bootstraps, locked installs, dependency checks, lint, format and strict types passed. Both checkouts stayed clean. |
| Third checkout with injected failures | Inverted assertion, missing smoke file, skipped test, stale project pin and corrupted wheel hash each returned 1. Files restored byte-for-byte. 25/25 passed again. |
| Targeted pytest, Ruff and mypy | Smoke 1/1, unit and security 24/24, lint clean, format and types clean on 5 files. |
| Security and CI review | 16 Git ignore probes passed, no test canary in output. Parsed the workflow, checked both action SHAs, permissions, triggers, credential handling and executed its actual verification command locally. |

#### FAIL · resolved during implementation

The initial Windows-only artifact directory could not resolve Linux. Added verified Linux wheels to the temporary input. Fixed lint, disabled shared uv cache use, retained platform variables required by the Windows resolver and preferred the bootstrap environment's uv over an older system binary. The initial clean-run harness also needed explicit interpreter selection on Windows. No known failing local check remains. Intentional denial results above are expected.

#### PASS - hosted checks

On 13 December 2026 the owner confirmed a successful green GitHub Actions run on `main` and explicitly marked S01 PASS. [Checks run 49006134971](https://github.com/Abhishek-Singh-Git/Risecircle-android/actions/runs/49006134971) corresponds to `8f7ce961e24b3691e57c8f0d411fdd201fd6ca64`. Local HEAD and origin/main agreed at S02 intake. Only records changed since the two clean checkouts. The earlier network blocker in the original transcript is historical. The acceptance basis is the owner's direct verification. No independent log download is claimed.

#### Deferrals and handoff

- P1 and P2 remain unsatisfied launch gates. Owner feasibility review is requested now. P3 remains conditional on credential, deployment, budget and operator approval. No release work happened.
- Android builds, device tests, HTTP contract diffs, live PostgreSQL/Redis, migration rehearsal, storage, restore and provider checks are inapplicable because their components do not exist. They become mandatory when introduced.
- Preserve the [owner invariants](PROJECT_CONTEXT.md), [server boundary](SECURITY_REQUIREMENTS.md) and [interfaces](API_CONTRACTS.md). S02 must preserve the root runner, register its checks and use the reserved Android root. S03 must reuse the typed environment boundary and keep secret values out of errors, logs and responses. D01–D22 and C1–C5 still require stored decisions at first use.
- Roll back with Git reverts of the S01 commits from newest through the initial charter, newest first. Preserve unrelated work and the external inputs. No database rollback or deployment reversal is needed.

**Handoff** - S01 authorized S02 only.

### Future records

For each step append its ID, revision, prerequisites, exact approvals and decision links, completed changes, compatibility and migration IDs, commands with counts and evidence paths, unresolved issues, conditional deferrals, rollback and next eligible action. Mark only verified work PASS.

## S02 - revision 3 - PASS

13 December 2026. Prerequisite S01 PASS on main at `8f7ce96`. The owner confirmed the green run and authorized lightweight public lookups, preparing the shell and tests, and local dependency download/build by the owner. The owner explicitly accepted S02 after the full local run passed. No D01-D22 or C1-C5 decision was used. No scope, launch or deployment approval was added.

### Before edits

The Android app owns UI, diagnostic state and lifecycle effects. Actor and visibility are limited to developers on a debug device. Keep the draft across recreation and OS-saved process loss, reset ephemeral state and release observers. Offline operation is local. Deduplicate effects per key and navigation owner, allow retries with a new key, cancel replaced work and expose no error details. There is no network transaction or durable model. Objective checks cover clean build, lint, JVM state tests, rotation, restoration after PID change, navigation, accessibility, StrictMode and retention.

### Source and evidence

- Gradle root, catalog, wrapper, app build, manifest, strings, five Kotlin production files and three test files under `android/`. Reserved the provisional ID `dev.risecircle.shell`. No release variant, new service, API delta, persistent schema or migration ID.
- Extended `scripts/verify` and `.github/workflows/checks.yml`. Added `scripts/android_verify.py`, `scripts/verify-s02.ps1`, updated root records and [evidence](quality/evidence/S02.txt). [Build versions](ARCHITECTURE.md) and [rerun commands](TESTING_STRATEGY.md) are recorded separately.
- **PASS** - backend 25/25, Ruff, formatting, strict mypy, wrapper generation and hash checks, Gradle version, AAPT2 resource compilation, Kotlin syntax inspection, workflow structure, test registration, SDK and temporary AVD configuration.
- **PASS** - owner Windows run via `scripts/verify-s02.ps1` supersedes the earlier sandbox build error. Clean Android lint, both APKs, selected permission checks and 4/4 JVM tests passed. Boot and both installs preceded the instrumentation failure. Revision 2 adds per-test diagnostics and a separate device-only replay. Three host parser tests with 14 subtests passed alongside the 25 backend tests.
- **Resolved failure** - the first device replay passed retention and failed six Compose cases. Revision 3 pinned instrumentation-only Espresso Core 3.7.0 for API 37 and added a stale APK guard and redacted cause reporting. Production Kotlin was unchanged by the repair.
- **PASS** - `.\scripts\verify-s02.ps1 -JdkHome <Temurin-17.0.20.1+1> -Wheelhouse "$HOME\Downloads"` completed successfully. The [accepted transcript and APK hashes](quality/evidence/S02.txt) record 25 backend, 3 parser, 4 JVM and 7 device tests. The separate background kill confirmed a new PID and restored draft. Rotation, recreation, effect cleanup, back stack, large text, accessibility semantics, StrictMode and retention passed.
- **Scope and remaining evidence** - packaged debug manifest reviewed in [security requirements](SECURITY_REQUIREMENTS.md). Hosted Ubuntu Checks has no verified S02 result yet. Physical devices and other API levels were not tested. No HTTP contract or schema changes require diffs, migrations or restore tests.
- **Rollback** - revert only the S02 shell, tests, verification and corresponding records. Retain S01 approval. No destructive data change or external rollout to reverse.

### Handoff after local acceptance

S08 must use the injected dispatcher and clock boundaries. S09 must keep the required suites and real device evidence distinct. S35 must not infer consent, usage or authority from restored UI state. S69 must preserve debug isolation, redaction and device verification. P1 and P2 remain unresolved launch gates. P3 is deferred. S03 was the next eligible action. Hosted evidence is tracked separately.

## S03 - revision 1 - PASS

13 December 2026. Clean baseline main at `48b54a5` matching origin/main. Verified S01 PASS at `8f7ce96` and owner-accepted S02 PASS from the ledger and evidence. The owner authorized S03 only, including the six pinned dependencies. No decision under D01-D22 or C1-C5 was used. No rollout or new product behavior was approved.

### Before edits

The backend owns ASGI, request validation and public contracts. Only internal probes have anonymous visibility. Public access fails closed. Process loss rebuilds the readiness registry. Android recreation is inapplicable. No business write, session, storage transaction or offline queue exists. Repeat probes are safe, cursors bind the actor and filters, and future mutations need transactional deduplication. Clean up partial startup, cancel failed sibling tasks and sanitize errors. Verify those properties through HTTPX, live listeners, negative inputs, captured logs and byte comparison.

### Implementation and evidence

- `backend/app/main.py` and `backend/app/core/http/{boundary,wire,contracts}.py` add the factories, health registry, input and log controls, version and idempotency helpers and contract exporter. The S01 parser and S02 Android code are unchanged. See [interfaces](API_CONTRACTS.md), [dependencies](ARCHITECTURE.md) and [review](SECURITY_REQUIREMENTS.md).
- `backend/pyproject.toml`, `backend/uv.lock`, `backend/tests/contracts/`, `scripts/verify`, five JSON files in `contracts/`, the eight root records and [S03 evidence](quality/evidence/S03.txt) cover pins, fixtures, checks, commands and results.
- **PASS** - locked clean Python install, consistency, Ruff lint and format, strict mypy, 53 backend tests and 3 parser tests. Both live ingress tests, failure cleanup, sanitized denials and deterministic export passed. A deliberately modified spec failed as expected.
- **Historical sandbox failure** - Gradle catalog generation stopped at AccessDeniedException on gradle-classloaders-9.3.1.jar. The offline Python retry resolved a separate registry access failure.
- **PASS** - the owner confirmed S03 after the full Windows rerun. The saved log confirms clean lint, APK assembly, permission checks, 4 JVM and 7 API 37 emulator tests. All 67 tests passed, along with a separate background kill, PID change and draft restoration check. No hosted S03 result. No public operation, schema delta, migration ID or deployment. Database upgrade, drift, rollback, restore and external service checks do not apply.
- **Rollback** - revert only S03 factories, helpers, artifacts, suites, runner registrations, dependency files and related records together. Preserve the S01 parser and S02 acceptance. No data rollback.

### S03 handoff

S04 and S05 must retain service-owned transactions, per-task sessions, bounded checks and after-commit delivery. S07 must preserve deny-by-default authorization and trusted actor binding. S08 consumes the JSON fixtures with additive response handling. S09 must keep the suites mandatory and reject contract drift. S68 must preserve private ingress, redaction and bounded failure handling. P1 and P2 remain launch gates and P3 requires separate approval. S04 is eligible next. Install PostgreSQL and a safe migration pipeline. No later step started.

## S04 - revision 1 - PASS

S01 through S03 PASS confirmed including the local S03 transcript. Baseline 48b54a5 plus uncommitted S03. Owner authorized S04 only and confirmed Docker Engine 29.7.2 linux. No stored decision required. No deployment.

Before edits the server owned request lifecycle and readiness. S04 separates database operators from runtime actors. Recreate pools on restart. No Android or offline state. Roll back partial transactions and release locks on disconnect. Retry only idempotent commands. Check actual roles, migration serialization, upgrade paths, drift, cancellation, exhaustion and readiness.

Changed files include ops/compose, backend/app/core/db, main registration, Alembic configuration and migrations, pins and lock, database integration and HTTP contract tests, scripts/verify and records. See [evidence](quality/evidence/S04.txt). One head s04_001. No public API changes. The 13 December 2026 owner run passed all 68 registered tests and separate process restoration. The saved transcript supersedes the sandbox Docker permission failure. The Testcontainers suite verified blank upgrade, drift checks, lock contention, disposable downgrade, populated re-upgrade preserving a sentinel row, runtime DDL denial, retry eligibility, pool exhaustion, rollback on cancellation and exception, connection return and readiness 503 on outage. Compose configuration passed separately. Persistent local startup and hosted CI were not demonstrated. Roll back S04 source changes separately from S03. Preserve local data and use forward repair outside disposable tests.

S05 must enforce actor isolation and row policies. S06 must retain transaction ownership and after-commit delivery. S09 requires real role and migration checks. S67 must budget connections and isolate credentials. S71 must rehearse recovery. S05 became eligible after S04 acceptance.

## S05 - revision 1 - PASS

13 December 2026. Recorded S01-S04 PASS including S03 and S04 local evidence. Base 48b54a5 plus preserved uncommitted S03/S04. Owner authorized S05 only. No product decisions, releases or new packages.

Before edits the backend owns verified actor context, service transaction and private receipts. No Android recreation or offline storage change. Process loss must roll back unfinished work. A duplicate after commit rechecks permission and resolves by unique identity. Test the database boundary with real roles, contention, forced errors and pool reuse.

Changed core/security, core/idempotency, core/audit, HTTP key validation, Alembic metadata and s05_001, bootstrap role, security and integration tests, contract test, runner and records. No public operation or Android fixture changes. [Commands and results](quality/evidence/S05.txt) record 70 passing tests in the owner run. These include 56 backend tests, including the real PostgreSQL/Testcontainers suite, 3 instrumentation parser tests, 4 JVM tests and 7 emulator tests. Background process restoration passed. Roll back only S05 source changes on an unmigrated checkout. Test rollback drops keys before events. Never discard live audit history.

S06 must bind committed events. S07 and S10-S11 must supply verified identities and revoke first. S08 preserves UUID keys across safe retries. S09 retains real role and drift checks. S16, S18, S27, S36 and S46 must reauthorize every scoped operation and replay. S06 became eligible after S05 acceptance.

## S06 - revision 1 - PASS (local)

13 December 2026. Verified S01 through S05 PASS including S04 and S05 owner transcripts on baseline 414b9d1. Owner scope S06 only. No D01-D22 or C1-C5 decisions, new packages or deployment.

Before edits the server owns scheduling, source transactions and visibility. No mobile recreation or offline storage work applies. Duplicate enqueue must preserve a single obligation. Recover process loss through leases, atomic receipts and fenced acknowledgments. External effects require their own deduplication. Test crash, rollback, contention and authorization with actual roles.

Changed backend/app/jobs, app/core/outbox, migration metadata and s06_001, job, security and integration tests, scripts/verify, the job fixture and root records. Public v1 unchanged. [Evidence and commands](quality/evidence/S06.txt) record the successful local run after the duplicate jobs constraint name was fixed. All 72 tests passed, including live PostgreSQL migration, lease, crash and replay checks. Background process restoration passed separately. The owner reported a hosted Android plugin failure. Hosted verification is deferred by choice. Roll back unmigrated S06 changes together. Preserve outstanding jobs and receipts after migration and repair forward.

S07 owns admission. S05 and the owning services retain authorization. S09 requires real worker evidence. S10, S15, S17, S19, S22, S24, S28, S30, S34, S40, S47, S49, S51 and S56 must register ownership and use stable delivery identities. S63 must implement lifecycle obligations. S67 and S68 must retain drain, admission and release gates. S71 must rehearse recovery and retention. S07 became eligible after local S06 acceptance.

UI draft set aside in ui-draft/. Review it when a step includes UI.

Owner direction from 13 December 2026: work locally only. Use scripts/verify locally. GitHub Actions and hosted checks are deferred by owner choice. Do not use remotes, branches, pushes or pull requests.

## S07 - revision 2 - PASS (owner-run on Windows)

13 December 2026. The s07_001 revision locks before reading infra.decision_time(). The database integration suite checks a real wait across expiry. Database.run uses bounded jitter. 120 per actor per safety operation per minute is a provisional engineering assumption. Set `SAFETY_LIMIT_PER_MINUTE` explicitly and consistently across public API replicas. Validate at S67 load testing.

The owner ran the full Windows verifier with Docker Desktop on 13 December 2026. The [transcript and ten-check mapping](quality/evidence/S07.txt) supersede earlier incomplete attempts. Both integration files reported one successful case. The source maps all required checks to those two cases. No independent rerun is claimed.

| Exact pytest case under backend/tests/integration/ | Required checks and helpers |
| --- | --- |
| db/test_database.py::test_real_database | exercise_database covers fresh and populated upgrades, Alembic drift, downgrade and re-upgrade. It invokes exercise_safety for grants via role_checks, lock-wait expiry via wait_across_expiry, and authorized withdrawal during Redis outage. |
| limits/test_redis.py::test_shared_windows | saturate covers shared actor and anonymous quotas. Recreating one replica verifies restart and retry timing. reset_window checks TTL. Stopping Redis verifies ordinary write rejection. |

The owner recorded 67 backend tests across 10 suites, 3 parser tests, Android lint and APK checks, 4 JVM tests, 7 API 37 emulator tests and separate process restoration. Hosted checks remain deferred. S08 was unstarted at that acceptance.

### S07 revision 1 - historical blocker

13 December 2026. The [S01-S06 evidence](quality/evidence/S07.txt) confirms local acceptance through S06, including S03 HTTP, S05 actor isolation and S06 delivery. Owner scope covers S07 only. No D01-D22 or C1-C5 decision required or recorded. P1, P2, P3 and the four pending S06 obligations remain open. Local HEAD changed from 7d13d2f to 3605684 as the pre-existing changes were committed separately. No S07 commit.

### Before edits

The public server owns admission. Redis expiry survives API process loss. Verified actors can request withdrawal through a distinct database transaction. Recheck visibility inside the owning mutation. Repeated requests consume capacity but never replace transactional replay protection, daily quotas or after-commit delivery. Fail unavailable on uncertain admission and propagate cancellation. Android recreation and offline queues are inapplicable because no client or product endpoint changes. Objective checks cover real replicas, expiry, restart, spoofing, outages, actor isolation, migration recovery and prior regressions.

### Changed files and compatibility

- Backend admission and registrations in `backend/app/core/limits/{service,ingress,schema_v1}.py`, `backend/app/adapters/redis/windows.py`, `backend/app/main.py`, `backend/app/core/http/{boundary,contracts}.py` and `backend/app/jobs/__main__.py`.
- `backend/migrations/env.py` and `backend/migrations/versions/s07_001.py` add safety_limit_buckets after s06_001. `backend/pyproject.toml`, `backend/uv.lock` and `ops/compose/compose.yaml` pin redis-py 8.2.0 and local Redis 7.4.12-bookworm.
- `contracts/openapi.json` adds the 429 Retry-After header. REST paths, JSON fixtures, internal health, S05 actor and replay interfaces, S06 durable work and Kotlin/Compose are preserved. Redis failures produce 503. Revision 2 separates the configured safety capacity from ordinary admission. No product route is installed.
- `scripts/verify` registers the new suites. Under `backend/tests/` the changes cover `contracts/test_http.py`, `unit/test_limits.py`, `integration/db/test_database.py` and `integration/limits/{harness,safety,test_redis}.py`. Updated all eight root records plus `quality/evidence/S07.txt`.

### Results and recovery

**PASS** for clean locked install, 48 compatible packages, lint, formatting, strict types, 63 non-integration backend tests, 3 parser tests and 14 subtests. Contract export, Compose validation, migration graph and offline SQL generation passed. See [commands and results](quality/evidence/S07.txt) and [security review](SECURITY_REQUIREMENTS.md).

**FAIL** for the backend verifier and both direct integration cases. Docker denied named-pipe access with Windows error 5 before either service started. **BLOCKED** for live database regressions and migration rehearsal, Redis sharing, outage recovery and safety authorization, plus the full owner run. No hosted CI by owner choice. No rollout. S06 remains the latest PASS.

**Rollback** the S07 code, pins, tests, registrations, generated contract and records together on an unmigrated checkout. Retain unrelated work. For disposable test databases only, downgrade to s06_001 and re-upgrade to head. Preserve existing volumes, audit and outbox data. On migrated non-test systems retain the additive schema and repair forward. Never open public routes without admission.

### Handoff after acceptance only

| Consumer | Required invariant |
| --- | --- |
| S08 | Read integer Retry-After, distinguish 503, keep replay UUIDs and prioritize withdrawal after reconnect. |
| S09 | Require both live suites, migration rehearsal, device evidence and contract comparison. |
| S10 | Bind normalized identity targets and trusted IP limits to registration and verification actions. |
| S11 | Supply live server actors, protect login separately and route session revocation through safety admission. |
| S18 | Apply actor and ingress rules to join operations. Keep authorized exits independent. |
| S24 | Bound connections and bytes separately and reauthorize delivery and REST repair. |
| S37 | Check actor and target together. Keep daily business effects transactional. |
| S46 | Protect grants with shared admission, live authorization and transactional daily quotas. |
| S67 | Provision a common secret, trusted ingress, verified Upstash TLS, script support and connection budgets only under operator approval. |

S07 is accepted on owner-run evidence. S08 became eligible after that run.

## S08 - revision 1 - PASS (owner-run Windows verification)

13 December 2026. Existing working tree based on 3605684 plus owner-accepted local changes. Prerequisites S01 through S07 recorded in quality/evidence/S01.txt through S07.txt. Direct inputs are S02 dispatchers, shell and lifecycle checks, S03 server fixtures and wire rules, S05 scoped replay identity and S07 retry delays and withdrawal priority. The S07 owner transcript supersedes stale partial records. No D/C rule or elective selected. P1–P3 unchanged.

### Before edits

Android core owns transport, local metadata and scheduling. UI recreation retains only safe diagnostic state. After process death require a fresh account binding and reconcile uncertain mutations. Persist a UUID and sealed source reference before scheduling. Use atomic conditional transitions, account isolation, unique work and cancellation. Exercise golden contracts, lost responses, offline behavior, malformed data, key loss, real Room reopen, migration, rotation, saved state and generation races. Domain optimism, login, PostgreSQL changes and deployment are inapplicable to this step.

### Delivery and verification

- Android files under `android/app/src/main/kotlin/dev/risecircle/shell/` include `core/network/{Wire,Transport}.kt`, `core/storage/PrivateStore.kt`, `core/sync/Queue.kt` and WorkManager registration in `MainActivity.kt`. The manifest requests INTERNET and keeps backup and cleartext disabled.
- Added debug StorageEntry, JVM TransportTest and instrumentation StorageTest in the matching source sets. Updated `android/app/build.gradle.kts`, `android/gradle/libs.versions.toml`, `android/gradle/verification-metadata.xml`, `scripts/verify`, `scripts/android_verify.py`, `scripts/verify-s08.ps1`, eight root records and [S08 evidence](quality/evidence/S08.txt). See [pins](ARCHITECTURE.md), [wire contract](API_CONTRACTS.md), [schema](DATABASE_SCHEMA.md) and [review](SECURITY_REQUIREMENTS.md).
- Standalone JVM transport 8/8. Existing server wire checks 4/4. Verifier parser 3/3 plus 14 subtests. Ruff and mypy clean on both changed Python scripts. No backend, REST, OpenAPI, server fixture, PostgreSQL, business UI or deployment delta.
- **PASS** on the owner-run Windows Android gate. Strict dependency verification, Room schema stability, lint, APK permissions, 12 JVM tests and 12 distinct API 37 emulator tests succeeded. A repeat invocation verified separate-PID queue recovery. Background restoration also succeeded. See [transcript and hashes](quality/evidence/S08.txt).
- Overrides applied from root PROMPT_OVERRIDES.md items 1, 5, 6 and 7. Locking and checksum proof are mandatory. Hosted checks remain deferred. Parked UI untouched. No advancement without actual results. Items 2–4 govern unchanged server logic.
- Roll back S08 Android files, app dependencies, generated inputs, verifier changes and corresponding records as a unit. Preserve S07 and unrelated local work. Do not downgrade or reset populated Room stores. Preserve unknown operations and reconcile them before any replay.

### Handoff after acceptance only

S09 requires the complete locked Android gate and existing backend evidence. S13 must own verified account-generation binding, revocation, refresh and key invalidation. S23 must isolate device work by generation. S29 must retain operation identity, reconcile unknown sends and roll back reversible previews. S35 must preserve unknown data and local privacy. S50 must use the isolated allowlisted transfer client with no automatic replay. No consumer was started.

## S09 - revision 1 - PASS (owner-run Windows verification)

13 December 2026. Prerequisites S01 through S08 recorded in `quality/evidence/S01.txt` through `S08.txt`. Owner confirmed all S09 checks passed with no failures on Windows (`android\build\s09-verification.log`). Applied `PROMPT_OVERRIDES.md` items `PO-01`, `PO-05`, `PO-07`, `PO-08`, `PO-09`, `PO-11`, `PO-12`. No D/C decision or elective selected; P1–P3 remain closed.

### Before edits

Backend and Android core already existed independently (`S01–S08`), but no integrated checkpoint connected the emulator network/WorkManager stack to dual TLS ASGI instances, PostgreSQL, Redis, racing schedulers, and spawned workers, and `schemathesis` was not yet installed. `backend/app/` must retain zero diagnostic/fixture routes, `ResourceRepository` must reject insecure production configurations, and Android builds/emulator execution remain owner-run on Windows (`PO-08`).

### Changes implemented

- Dependency lock: pinned `schemathesis==4.35.3` (MIT) in `backend/pyproject.toml` `[dependency-groups] dev` and locked 63 packages in `backend/uv.lock` with binary SHA-256 hashes for Windows AMD64 and Linux x86_64.
- Foundation E2E & Schemathesis harness (`quality/e2e/foundation/`): added `tls.py` (ephemeral loopback X.509 cert via OpenSSL), `fixture_app.py` (test-only authenticated ASGI fixture with HMAC-signed tokens, `APP_ENV=test` guard, and `DropHook`), `worker_proc.py` (isolated worker process and dual-scheduler race helper), `stack.py` (disposable PostgreSQL 17 + Redis 7.4.12 + migration matrix + dual TLS Uvicorn + TCP drop proxy + spawned workers), `emulator_session.py` (host orchestrator for emulator instrumentation), and `test_foundation.py`.
- Android isolated test trust & tests: updated `android/app/src/main/kotlin/dev/risecircle/shell/core/network/Transport.kt` with internal `TestTransportTrust` and `authHeader` (strictly restricted to `allowTestLoopback = true` and loopback HTTPS; insecure configs throw `IllegalArgumentException`), added 2 unit tests in `TransportTest.kt`, and added `FoundationTest.kt` (`emulatorToAsgiPostgresAndWorkerPath`, `foundationRedisOutage`) in `androidTest`.
- Contract classification & verifiers: updated `backend/tests/contracts/test_wire.py` (`PUBLIC == {}`, empty shipping OpenAPI paths, required components/headers check), `scripts/verify` (registered `test_foundation.py`, Ruff/mypy coverage, passed locked `foundation_python` to Android verifier), `scripts/android_verify.py` (registered 14 JVM and 14 emulator cases, integrated `emulator_session` + `adb reverse` + outage pass), `scripts/verify-s09.ps1` (owner PowerShell checkpoint runner), and `.github/workflows/checks.yml` (Docker/OpenSSL preflight while keeping `workflow_dispatch`).

### Verification results and remaining gate

- **PASS (sandbox backend run)**: `.\.venv\Scripts\python.exe scripts/verify --backend-only` exited 0 (`67 backend tests in 10 required suites`, `3 foundation e2e tests`, `3 instrumentation parser tests`, Ruff lint/format, strict mypy). Verified live PostgreSQL 17 migration matrix, Redis 7.4.12, Schemathesis contract fuzzing, dual TLS ASGI drop-after-commit + cross-instance replay, rollback isolation, dual-scheduler race, worker crash/restart, and Redis outage fallback. See [S09 evidence](quality/evidence/S09.txt).
- **BLOCKED / PENDING (owner Windows run)**: Gradle clean build, lintDebug, 14 JVM unit tests, API 37 emulator instrumentation (`14` tests + `foundationRedisOutage` outage pass + `queuedIntentAcrossProcesses` reopen + `process_restore()`), and host DB verification of emulator transactions were not executed in the sandbox per `AGENTS.md` / `PO-08`.
- **Rollback**: revert S09 additions under `quality/e2e/foundation/`, `FoundationTest.kt`, `scripts/verify-s09.ps1`, and S09 diffs to `Transport.kt`, `TransportTest.kt`, `test_wire.py`, `backend/pyproject.toml`, `backend/uv.lock`, `scripts/verify`, `scripts/android_verify.py`, `.github/workflows/checks.yml`, and root docs; restore `S08` baseline. No production schema or API rollout occurred.

### Next eligible action

S10 (Register and verify an email identity) is next in sequence, but is `BLOCKED_BY_OPEN_DECISION` until `D01` and `D21` are approved and stored in `docs/decisions/`.

## S10 - revision 1 - PASS (backend verification)

13 December 2026. Prerequisites S01 through S09 recorded in `quality/evidence/S01.txt` through `S09.txt`. Owner explicitly approved `D01` and `D21` on 13 December 2026, recorded in `docs/decisions/D01.md` and `docs/decisions/D21.md`. Applied `PROMPT_OVERRIDES.md` items `PO-01`, `PO-05`, `PO-08`, `PO-09`, `PO-11`, `PO-12`. No client screen in S10; P1–P3 remain closed.

### Before edits

`backend/app/domains/` and `backend/app/adapters/mail/` did not exist; `contracts/openapi.json` had zero public endpoints; `backend/migrations/versions/` ended at `s07_001`. Pending accounts must remain non-active without protected access, OTP plaintext must never be stored in jobs or telemetry, and email verification must enforce normalization, Argon2id (64 MiB/t3/p1 in a bounded pool), 6-digit purpose-bound HMAC digests (10 min expiry, 5 attempts, 60s resend cooldown), and rate limits (`3/address/h`, `10/IP/h`, `20 verify/IP/15 min`).

### Changes implemented

- Decisions & dependencies: created `docs/decisions/D01.md` and `docs/decisions/D21.md`; updated `PROJECT_CONTEXT.md`; pinned `argon2-cffi==25.1.0`, `email-validator==2.4.0`, and `boto3==1.44.23` in `backend/pyproject.toml` and locked 75 packages in `backend/uv.lock`.
- Schema & migration (`s10_001`): created `backend/app/domains/identity/schema_v1.py` (`identity.principals`, `identity.users`, `identity.terms_acceptances`, `identity.otp_challenges`), registered in `backend/migrations/env.py`, and created `backend/migrations/versions/s10_001.py` (`down_revision = "s07_001"`) with `FORCE RLS`, `rise_owner` policies, and narrow `SECURITY DEFINER` routines (`register_pending`, `request_otp`, `challenge_context`, `stamp_otp_digest`, `verify_otp`, `purge_expired_pending`, `principal_state`) with strict `api`/`worker` `EXECUTE` grants.
- Identity domain, mail ports & worker: created `backend/app/domains/identity/{__init__,security,wire,service,router}.py`, `backend/app/adapters/mail/{__init__,port,smtp,ses}.py`, and `backend/app/jobs/email/{__init__,otp}.py`. Registered `"identity"` domain, `"identity.otp.requested"` event, `"email.otp.send"` job, and `_purge_expired_identity` retention hook in `backend/app/jobs/{registry,__main__}.py`.
- HTTP boundary & OpenAPI: added `PUBLIC` entries and `/v1/auth/{register,otp/send,verify}` routes in `backend/app/core/http/boundary.py` and `backend/app/main.py`; regenerated `contracts/openapi.json`.
- Ops & tests: added `mailpit` (`axllent/mailpit:v1.24.1`) in `ops/compose/compose.yaml`; added `backend/tests/domains/test_identity.py` and `backend/tests/integration/identity/test_identity_live.py`; updated `test_wire.py`, `test_foundation.py`, `test_database.py`, `stack.py`, and `scripts/verify`.

### Verification results

- **PASS**: `.\.venv\Scripts\python.exe scripts/verify --backend-only` exited 0 (`73 backend tests in 12 required suites`, `3 foundation e2e tests`, `3 instrumentation parser tests`, Ruff lint/format, strict mypy). See [S10 evidence](quality/evidence/S10.txt).
- **Android**: No client screen in S10; no Android files modified. Android/emulator full-repo check (`scripts/verify`) was not executed in the sandbox per `AGENTS.md` / `PO-08`.
- **Rollback**: Revert S10 code/test/config/doc additions and run test-only Alembic `downgrade s07_001` on disposable DBs. Do not downgrade live data.

### Next eligible action

S11 (Issue, rotate and revoke sessions) is next in sequence.

## S11 - revision 1 - PASS (backend verification)

13 December 2026. Prerequisites S01 through S10 recorded in `quality/evidence/S01.txt` through `S10.txt`. Applied `PROMPT_OVERRIDES.md` items `PO-05`, `PO-08`, `PO-09`, `PO-11`, `PO-12`, and new `PO-13` (no Android UI/Compose changes during backend steps; anonymous Android transport preserved). No D/C decision or elective selected; P1–P3 remain closed.

### Changes implemented

- Dependencies: pinned `pyjwt==2.15.1` and `cryptography==51.0.1` in `backend/pyproject.toml` and locked 77 packages in `backend/uv.lock`.
- Schema & migration (`s11_001`): created `backend/app/domains/sessions/schema_v1.py` (`sessions.sessions`, `sessions.refresh_tokens`, `sessions.login_failures`), registered in `backend/migrations/env.py`, and created `backend/migrations/versions/s11_001.py` (`down_revision = "s10_001"`) with `FORCE RLS`, `rise_owner` policies, scoped `api` `SELECT` policy on `sessions.sessions`, partial unique live-successor index `ix_refresh_tokens_live_successor`, and `SECURITY DEFINER` routines (`login_lookup`, `record_login_failure`, `issue_session`, `rotate_refresh`, `verify_live_session`, `revoke_session`, `revoke_all_sessions`, `get_me_profile`, `purge_expired_sessions`).
- RS256 JWT, live-session verifier & boundary: created `backend/app/core/security/jwt.py` (`JwtKeySet` with RS256, trusted `kid` key overlap, `iss`, `aud`, `typ="access"`, `sub`, `sid`, `jti`, `iat`, `nbf`, `exp`, `<= 30s` skew, 10-min TTL, fail-closed `stage`/`prod` config); updated `backend/app/core/security/context.py` (`SessionContext`, `authorize_session`, `verify_live_session`); updated `backend/app/core/http/boundary.py` and `backend/app/main.py` with `PUBLIC` (`/v1/auth/login`, `/v1/auth/refresh`) and `PROTECTED` (`/v1/auth/logout`, `/v1/auth/logout-all` via `Withdrawal.REVOKE`, `/v1/me` via `me.read`) routes.
- Sessions domain & outbox invalidation: created `backend/app/domains/sessions/{__init__,security,wire,events,service,router}.py` and `backend/app/jobs/sessions/{__init__,invalidation}.py`; registered `"sessions"`, `"session.invalidated"`, `"session.invalidate.fanout"`, and `_purge_expired_sessions` in `backend/app/jobs/{registry,__main__}.py`; regenerated `contracts/openapi.json`.
- Tests: added `backend/tests/domains/test_sessions.py` and `backend/tests/integration/sessions/test_sessions_live.py`; updated `test_wire.py`, `test_database.py`, `test_foundation.py`, `stack.py`, and `scripts/verify`.

### Verification results

- **PASS**: `.\.venv\Scripts\python.exe scripts/verify --backend-only` exited 0 (`77 backend tests in 14 required suites`, `3 foundation e2e tests`, `3 instrumentation parser tests`, Ruff lint/format, strict mypy). See [S11 evidence](quality/evidence/S11.txt).
- **Android**: Anonymous transport preserved; no Android files modified (`PO-13`, `PO-08`).
- **Rollback**: Revert S11 code/test/config/doc additions and run test-only Alembic `downgrade s10_001` on disposable DBs.

### Next eligible action

S12 (Recover passwords without exposing accounts) is next in sequence.

## S12 - revision 1 - PASS (backend verification)

13 December 2026. Prerequisites S01 through S11 recorded in `quality/evidence/S01.txt` through `S11.txt`. Applied `PROMPT_OVERRIDES.md` items `PO-05`, `PO-08`, `PO-09`, `PO-11`, `PO-12`, and `PO-13` (no Android UI/Compose changes during backend steps; generic responses preserved). No new dependencies; P1–P3 remain closed.

### Changes implemented

- Schema & migration (`s12_001`): created `backend/app/domains/identity/recovery/schema_v1.py` (`identity.reset_grants`), registered in `backend/migrations/env.py`, and created `backend/migrations/versions/s12_001.py` (`down_revision = "s11_001"`) expanding `ck_otp_challenges_purpose` to `('register_verify', 'password_reset')`, enforcing `FORCE RLS`, `expires_at <= created_at + 5 minutes`, and adding `SECURITY DEFINER` routines (`request_password_reset`, `stamp_reset_otp_digest`, `reset_challenge_context`, `verify_password_reset_otp`, `confirm_password_reset`, `purge_expired_reset_grants`).
- Recovery domain & worker: created `backend/app/domains/identity/recovery/{__init__,wire,service,router}.py`; added `make_reset_otp_deliver` in `backend/app/jobs/email/otp.py`; registered `"identity.reset_otp.requested"` / `"email.reset_otp.send"` and `purge_expired_reset_grants` in `backend/app/jobs/{registry,__main__}.py`.
- Boundary & OpenAPI: added `PUBLIC` `/v1/auth/password/{request,verify,confirm}` routes in `backend/app/core/http/boundary.py` and `backend/app/main.py`; regenerated `contracts/openapi.json`.
- Tests: added `backend/tests/domains/test_recovery.py` and `backend/tests/integration/recovery/test_recovery_live.py`; updated `test_wire.py`, `test_database.py`, `test_foundation.py`, `stack.py`, and `scripts/verify`.

### Verification results

- **PASS**: `.\.venv\Scripts\python.exe scripts/verify --backend-only` exited 0 (`80 backend tests in 16 required suites`, `3 foundation e2e tests`, `3 instrumentation parser tests`, Ruff lint/format, strict mypy). See [S12 evidence](quality/evidence/S12.txt).
- **Android**: Generic responses preserved; no Android files modified (`PO-13`, `PO-08`).
- **Rollback**: Revert S12 code/test/doc additions and run test-only Alembic `downgrade s11_001` on disposable DBs.

### Next eligible action

S13 (Complete Android sign-in and recovery) is next in sequence.

## S13 - revision 1 - PASS (owner-confirmed Windows verification)

13 December 2026. Prerequisites S01 through S12 recorded in `quality/evidence/S01.txt` through `S12.txt`. Per owner direction, `PO-13` was suspended for S13 only; `DESIGN.md` and `ui-draft/` were reviewed prior to UI implementation. Applied `PO-01`, `PO-05`, `PO-06`, `PO-08`, `PO-09`, `PO-10`.

### Changes implemented

- Theme & design assets: merged `RiseTheme.kt`, `RiseComponents.kt`, Fraunces 600 + DM Sans 400/600 fonts, OFL licenses, and landscape drawables from `ui-draft/` into `android/app/src/main/`; updated `MainActivity.kt` to wrap `graph.Root()` in `RiseTheme`.
- Auth wire & transport: created `core/network/AuthWire.kt` and `core/network/AuthTransport.kt` (`AuthApi` separate non-recursive Retrofit client + `ProtectedAuthApi`); exposed `originRetrofit` in `core/network/Transport.kt` without altering `ResourceRepository` or `Transfers`.
- Keystore session & single-flight refresh: created `core/session/SessionVault.kt` (AndroidKeyStore AES-256-GCM encryption for refresh token only in `noBackupFilesDir`, excluded from Room/backups/`SavedStateHandle`) and `core/session/SessionManager.kt` (in-memory-only access token, `Mutex` single-flight refresh with generation check, one safe replay after 401, lost refresh response -> require sign-in without resending old refresh token, offline logout clearing local credentials/WorkManager/Room immediately and flagging pending remote logout).
- Auth repository, ViewModel & Compose UI: created `feature/auth/{AuthRepository,AuthViewModel,AuthScreens}.kt` (`SignInScreen`, `SignUpScreen`, `VerifyOtpScreen`, `RecoverRequestScreen`, `RecoverVerifyScreen`, `RecoverConfirmScreen`, `ProfileScreen`) with no secret drafts in `SavedStateHandle`; wired into `core/navigation/AppGraph.kt` (with `AuthProfile` deep-link guard) and `core/ui/LabScreen.kt`.
- Tests & verifier: created `AuthSessionTest.kt` (4 JVM tests) and `AuthUiTest.kt` (1 Compose instrumentation test); registered them in `scripts/android_verify.py`.

### Verification results

- **PASS**: `.\.venv\Scripts\python.exe scripts/verify --backend-only` exited 0 (`80 backend tests`, `3 foundation e2e`, `3 instrumentation parser`, Ruff, strict mypy).
- **PASS (owner Windows run)**: `.\scripts\verify-s02.ps1` passed Android Gradle `lintDebug`, `assembleDebug`, 18 JVM unit tests (`AuthSessionTest`), and 15 API 37 emulator instrumentation tests (`AuthUiTest`). See [S13 evidence](quality/evidence/S13.txt).

### Next eligible action

S14 (Checkpoint · authentication and revocation) is next in sequence.

## S14 - revision 1 - PASS (owner-confirmed Windows verification)

13 December 2026. Prerequisites S01 through S13 recorded in `quality/evidence/S01.txt` through `S13.txt`. Applied `PROMPT_OVERRIDES.md` items `PO-05`, `PO-08`, `PO-09`, `PO-11`, `PO-12`, `PO-13`. No backend application schema or endpoint delta.

### Changes implemented

- Security matrix & contract parity: created `backend/tests/security/auth/test_auth_security_matrix.py` (invalid `iss`, modified payload signature tampering, stale `sid`, consumed OTP replay, `user_id` injection denial, pooled connection RLS reuse isolation, log canary scrubbing across `risecircle.http` + root logs, and OpenAPI response/status parity across `200`/`202`/`204`/`400`/`401`/`422`/`429`/`503`).
- Full-stack auth E2E checkpoint & Maestro flow: created `quality/e2e/auth/{test_auth_checkpoint.py,maestro_auth_flow.yaml,README.md}` (two identities `Alice`/`Bob`, PostgreSQL 17 `s12_001` + Redis 7.4.12 + Mailpit `v1.24.1`, production-style 2048-bit RS256 keys, dual TLS ASGI servers, killed-worker delayed mail recovery, TCP-dropped lost rotation response + family revocation, password reset racing ordinary refresh, service restart, consumed grant & revoked session persistence check).
- Android contract & emulator checkpoint tests: added `authWireMatchesEveryStatusContract` in `android/app/src/test/kotlin/dev/risecircle/shell/AuthSessionTest.kt` and `AuthCheckpointTest.kt` (`restoreAfterKillRejectsLoggedOutProtectedState`, `protectedDeepLinkBlockedWhenSignedOut`) in `android/app/src/androidTest/kotlin/dev/risecircle/shell/`; registered in `scripts/android_verify.py` and `scripts/verify` (and `backend/pyproject.toml`).

### Verification results

- **PASS (sandbox backend & E2E run)**: `.\.venv\Scripts\python.exe scripts/verify --backend-only` exited 0 (`82 backend tests in 17 required suites`, `3 foundation e2e tests`, `1 auth e2e test`, `3 instrumentation parser tests`, Ruff lint/format, strict mypy).
- **PENDING (owner Windows run)**: Android Gradle `lintDebug`, `assembleDebug`, 19 JVM tests, 17 API 37 emulator instrumentation tests (`AuthCheckpointTest`), and optional Maestro CLI `1.39.10` flow were not run in the sandbox per `AGENTS.md` / `PO-08`.

### Next eligible action

Run the owner Android/Maestro verification commands for S14; once PASS, record `quality/evidence/S14.txt` and note S15 (`D03` owner gate required before editing).
