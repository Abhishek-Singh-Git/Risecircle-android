# RiseCircle project charter

## 2026-12-14 | Android conventions

PO-08 assigns builds to the owner. Missing local verification after S13 let incompatible references accumulate until the first full local compile. Record the owner result separately from source delivery.

- `Outcome` variants are `Received`, `Denied`, `Unavailable`, `Unknown`. `SessionState` uses `Restoring`, `SignedOut`, `Authenticated`.
- Use `originRetrofit(...)`, `sessions.withAuthenticatedCall` and `Problem.name`. Retire `Transport.build`, `callOutcome` and `problem.detail`.
- `AuthTransport.kt` defines `AuthApi` (`register`, `sendOtp`, `verifyOtp`, `login`, `refresh`, `requestPasswordReset`, `verifyPasswordReset`, `confirmPasswordReset`) and `ProtectedAuthApi` (`logout`, `logoutAll`, `me`). `AuthWire.kt` defines DTOs.
- Session dependencies include `RefreshVault` (`SessionVault.kt:19`) and `LocalAccountCleaner` (`SessionManager.kt:53`).
- S23 originally claimed five Kotlin files. `e7d3a3d` included three. `07b7d89` added `PushWire.kt` (PushApi, DTOs, PushModule) and `NotificationChannels.kt` (showVerifiedUpdate). All five compiled and the JVM suite passed.

## PLANNED (from PRD)

Source: `01_PRD_NOTES.md`, Parts 1 and 4. RiseCircle is an Android app where people set goals, decide how named friends may help, and compete within private circles. The person giving permission keeps control. A circle membership or rotating assignment alone grants no observation rights.

**Mandatory capabilities**

- Verified accounts, private circles, safe exit, reporting, moderation and deletion.
- Revocable helper contracts, rotating helpers, activity and screen-time controls, reminders, nudges, alerts, temporary restrictions and private recovery.
- Goals, logs, proof and log challenges, reviews, written appeals, per-circle weekly competition, teams, shared rituals, group text chat and notifications.

**Excluded** are payments, ads, subscriptions, monetary stakes, other clients, public profiles or search, global rankings, direct messages, general chat attachments and read receipts. No helper defaults on, client-awarded points, retained proof, policy workarounds or premature telemetry. O1–O5 remain unselected, including voice notes. The fixed stack is in `ARCHITECTURE.md`.

**Owner clarifications** preserve all core features. Keep distribution closed pending policy and device evidence. Appeals use only statements, decision history and timestamps. A 12-hour unanswered review is unreviewed, worth 5 when counted versus 10 verified. Count at most three wins daily. Lower use earns at most 30 per day. Unknown usage stays unknown. Use the [approved D18 selection and usage rules](docs/decisions/D18.md) for counted wins and incomplete days.

## OBSERVED IN REPO

As of 2026-12-23 all 22 D decisions have approved records under [docs/decisions](docs/decisions/). The register points to existing owner decisions. A decision does not prove implementation, operational readiness or release clearance. See [the ledger](IMPLEMENTATION_STATUS.md) for verification and [Track D gaps](quality/evidence/TRACK_D_INTEGRATION_GAPS.md) for the Android limits. The tracked REST contract now contains 99 operations.

| ID | Topic | Status | Approval path | Dependent code and first use |
| --- | --- | --- | --- | --- |
| D01 | Audience and account entry | APPROVED | [docs/decisions/D01.md](docs/decisions/D01.md) | S10+ |
| D02 | Membership | APPROVED | [docs/decisions/D02.md](docs/decisions/D02.md) | S18+ |
| D03 | Time and edits | APPROVED | [docs/decisions/D03.md](docs/decisions/D03.md) | S15+ |
| D04 | Personal growth | APPROVED | [docs/decisions/D04.md](docs/decisions/D04.md) | S27+ |
| D05 | Notifications | APPROVED | [docs/decisions/D05.md](docs/decisions/D05.md) | S22+ |
| D06 | Moderation and restricted contact | APPROVED | [docs/decisions/D06.md](docs/decisions/D06.md) | S17+ |
| D07 | Group communication | APPROVED | [docs/decisions/D07.md](docs/decisions/D07.md) | S25+ |
| D08 | Grants | APPROVED | [docs/decisions/D08.md](docs/decisions/D08.md) | S32+ |
| D09 | Helper rotation | APPROVED | [docs/decisions/D09.md](docs/decisions/D09.md) | S34+ |
| D10 | Screen time and activity | APPROVED | [docs/decisions/D10.md](docs/decisions/D10.md) | S35+ |
| D11 | Intervention pacing | APPROVED | [docs/decisions/D11.md](docs/decisions/D11.md) | S38+ |
| D12 | Support limits and queue | APPROVED | [docs/decisions/D12.md](docs/decisions/D12.md) | S37+ |
| D13 | Recovery | APPROVED | [docs/decisions/D13.md](docs/decisions/D13.md) | S42+ |
| D14 | Challenge configuration | APPROVED | [docs/decisions/D14.md](docs/decisions/D14.md) | S44+ |
| D15 | Proof intake and viewing | APPROVED | [docs/decisions/D15.md](docs/decisions/D15.md) | S46+ |
| D16 | Log verification | APPROVED | [docs/decisions/D16.md](docs/decisions/D16.md) | S44+ |
| D17 | Appeal and cleanup | APPROVED | [docs/decisions/D17.md](docs/decisions/D17.md) | S53+ |
| D18 | Ranking details | APPROVED | [docs/decisions/D18.md](docs/decisions/D18.md) | S56+ |
| D19 | XP, teams and week close | APPROVED | [docs/decisions/D19.md](docs/decisions/D19.md) | S56+ |
| D20 | Shared rituals | APPROVED | docs/decisions/D20.md | Owner approved 2026-12-14 for S62 |
| D21 | Retention and deletion | APPROVED | [docs/decisions/D21.md](docs/decisions/D21.md) | S10, S63+ |
| D22 | Operating targets | APPROVED | [docs/decisions/D22.md](docs/decisions/D22.md) | S67+ |
| C1 | Thank-you moment | OPEN | None | None identified. First use O1 |
| C2 | Friend voice note | OPEN | None | None identified. First use O2 |
| C3 | Kind comeback | OPEN | None | None identified. First use O3 |
| C4 | Recap card | OPEN | None | None identified. First use O4 |
| C5 | Real-life reward | OPEN | None | None identified. First use O5 |

**Launch BLOCKED / NO-GO.** No clearance record in `docs/decisions/` or `quality/evidence/`. The following gates are open under Part 4 of `01_PRD_NOTES.md`.

| Gate | Step and status | Missing evidence |
| --- | --- | --- |
| P1 | S72–73 NOT_STARTED | Channel and privacy determination for the actual adult monitoring and intervention design |
| P2 | S74–75 NOT_STARTED | Consumer device proof of exit, expiry, offline and crash recovery and essential-app protection |
| P3 | S70, S76–77 NOT_STARTED | App ID, operator approvals, regions, credentials, staff, email domain, privacy and deletion process, budgets, SLO ownership and signed channel |

---

## Historical implementation records

For UI work read [DESIGN.md](DESIGN.md) first. Follow [AGENTS.md](AGENTS.md) for design review and local Android verification. Skip design review for backend, database and logic-only work.

S01 · 12 December 2026 · Launch blocked

## Owner-confirmed scope

Friends, couples and groups agree on how to support each other. All original core capabilities are mandatory. Consent controls what helpers can see and do, including peer last activity, monitoring and temporary app control. A reminder, a friend's nudge, a partner alert and an authorized temporary restriction form the four stages. No automatic escalation threshold is approved here.

Private screen-time recovery, real-life goals, reviewed challenges, log challenges, weekly ranking, rotating partners, shared rituals and group chat remain in scope. There are no money features.

| Invariant | Consequence |
| --- | --- |
| Review expires 12 hours after valid submission | An unanswered submission passes as **unreviewed**. A separate 12-hour section cleanup must never decide a case. |
| Appeals use written statements, decision history and timestamps only | Never retain proof for appeals, including admin copies or backups. |
| Count at most three wins a day | A counted verified win earns 10 points. A counted unreviewed pass earns 5. |
| Lower use can earn up to 30 points | Unknown use is never a measured zero. The scoring curve and win selection rule still require approval. |

## Step order and decisions

Proceed in order. Record verified evidence before advancing. A missing mandatory check blocks the current step. Reconcile all affected root records after each step. Changes to architecture or behavior require owner review.

| Steps | Scope |
| --- | --- |
| S01–S09 | Foundation |
| S10–S21 | Identities and circles |
| S22–S31 | Communications and growth |
| S32–S43 | Consent and wellbeing |
| S44–S55 | Challenges |
| S56–S62 | Competition and rituals |
| O1–O5 | After S62, execute only individually selected electives in numeric order. Otherwise proceed to S63. |
| S63–S71 | Privacy and operations |
| S72–S77 | Platform and release |

**Unselected individually** — O1 thanks, O2 voice, O3 comeback, O4 recap and O5 real-life plans. D01–D22 have approved records. C1–C5 remain open. Before using an elective, store the explicit, dated owner decision, scope and evidence in `docs/decisions/`. No example, proposal or silence authorizes a product rule.

## Conditional gates

P1 requires written distribution clearance for the actual adult peer monitoring design. P2 requires supported, reversible enforcement demonstrated on real devices. Both remain open and block launch. Request owner feasibility review now. P3 separately requires operator credentials, deployment, budget and operator approvals. No provisioning or deployment is authorized.

## Verified starting point

The supplied GitHub repository was empty at inspection. The two input documents remain outside the new local checkout. S01 provides isolated configuration parsing, a locked test environment and a CI workflow. No product capability is implemented. See the [step ledger](IMPLEMENTATION_STATUS.md) for verification scope, evidence and handoff.

## S02 development boundary

S01 passed with owner-confirmed hosted evidence. The owner accepted S02 after the full Windows and API 37 emulator run passed. Hosted S02 CI is unverified. S03 began from the accepted S02 baseline at `48b54a5`. The diagnostic lab is for developers with synthetic input only. It adds no product rules or user journeys. API 29 is the minimum. Compile and target API 37 for Android 17. Compatibility with the minimum and intervening releases is not certified by an API 37 run.

## S03 server boundary

The service has private health checks and a public listener with no anonymous routes. No identity, user data or business action is available. The owner accepted S03 after the full Windows run passed. No D01-D22 or C1-C5 decision was required or stored. Release gates and elective selections are unchanged.

## S04 database foundation

S04 passed the full local verification run using disposable PostgreSQL 17. No domain data, Android storage or new product decision.

## S05 internal security boundary

S05 passed the owner run including real PostgreSQL checks. No public identity, feature or user rule. No D01-D22 or C1-C5 decision used.

## S06 durable work

S06 passed local PostgreSQL and Android verification. Owner direction from 13 December 2026: work locally only. Use scripts/verify locally. GitHub Actions and hosted checks are deferred by owner choice. Do not use remotes, branches, pushes or pull requests. No new product decisions or public features. The named obligations lifecycle.deletion, lifecycle.retention, projection.repair and event.delivery remain unresolved. Stage and production gates are closed.

## S07 - accepted on Windows

120 per actor per safety operation per minute is a provisional engineering assumption. Set `SAFETY_LIMIT_PER_MINUTE` explicitly and consistently across public API replicas. Validate at S67 load testing.

S07 is the latest verified step. S07 adds shared admission for future registered routes and protects revocation, exit and account deletion from Redis outages. No public operation or actual withdrawal workflow exists yet. The app still denies unknown v1 traffic. Daily business rules remain transactional. The [owner transcript](quality/evidence/S07.txt) covers both integration suites. No new product decision, hosted run or deployment.

## S08 - PASS (owner-run Windows verification)

Android transport and private storage passed the Windows Android gate. The existing diagnostic app remains the only UI. No account, actual mutation, production host or product workflow is enabled. No D/C decision was needed. The [S08 record](quality/evidence/S08.txt) separates standalone JVM checks from device evidence.

## S09 - PASS (owner-run Windows verification)

Backend, Schemathesis contract fuzzing, disposable PostgreSQL migration matrix, dual TLS ASGI instances, racing schedulers, worker restart, Redis outage fallback, and the full Windows Android + emulator E2E checkpoint passed (`quality/evidence/S09.txt`). No product feature, shipping diagnostic route, or D/C decision was introduced. S10 is next in sequence, gated on `D01` and `D21` owner approvals.
