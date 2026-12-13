# FILE 01 - PRD NOTES (plain-text edition of the Android PRD)

Source: Android-PRD-Reader.html (implementation manual dated 12 Dec 2026). All styling, navigation, JavaScript and HTML were removed. Tables were converted to compact bullet records. Nothing of substance was dropped from Parts 1-5 and 7-8. Part 6 (the prompt library) lives in FILE 02 as per-step digests.

READ FILE 00 FIRST. This session is an AUDIT / DOCUMENTATION-ONLY session. Nothing in this file is an order to build, run, install, migrate or deploy anything. It is background knowledge so you can compare the real repository against what the owner actually asked for.

Launch status according to the PRD: BLOCKED / NO-GO (policy gate P1, device gate P2 and operator inputs P3 are unsatisfied).

## GLOSSARY (read first)

- PRD = this product requirements document. It describes an Android app, "Social accountability & personal growth", plus its Python backend.
- Doer = a user who sets a goal and defines how friends may help. Helper = a friend who has accepted a contract from the doer. Circle = a private group (friends / couple), capacity 2-20, one leader.
- Contract / grant = a versioned, revocable permission set the doer gives one named helper. Everything is OFF by default. Membership alone never grants any permission.
- Four-stage intervention = reminder -> friend nudge -> partner alert -> temporary app timeout (each stage needs its own grant and limits).
- Proof / evidence = photo / screenshot / <=10 s video for a challenge. Viewed once by a reviewer, then hard-deleted. NEVER retained for disputes or backups.
- Unreviewed pass = a challenge that passes automatically after 12 h without a reviewer decision (5 competitive points instead of 10). It must always stay labelled "unreviewed".
- S01-S77 = required implementation steps (strict linear order). O1-O5 = five OPTIONAL steps, all currently NOT selected (skip them). "Checkpoint" steps (S09, S14, S21, S26, S31, S43, S55, S61, S66, S70, S76) are verification gates.
- D01-D22 = proposed product/engineering rules in the Decision Register. C1-C5 = proposed rules for optional steps O1-O5. EVERY ONE IS "OPEN" (not approved) until the owner approves the exact wording and it is stored in docs/decisions/. Nothing may be inferred.
- P1 = Play-policy / data-protection clearance for real peer monitoring. P2 = proof that real cross-app enforcement works on consumer phones. P3 = operator inputs (app ID, regions, credentials, moderation staff, budgets, etc.). None are satisfied today, so launch is BLOCKED / NO-GO.
- RLS = PostgreSQL Row Level Security. Outbox = table of events committed in the same transaction as the change, delivered later by workers.
- PASS / FAIL / BLOCKED = the only allowed outcomes of a step or test. A test that could not run is BLOCKED, never PASS.


---

## PART 1 - PRODUCT ANALYSIS AND OWNER DECISIONS

### Product and release verdict

A person sets a goal and defines exactly how a friend can help. The friend can respond within those limits. The person returns to a focus or breathing session after a lapse, submits evidence of a challenge and sees their progress in a weekly competition. The product works when friends help each other spend more time on their goals while retaining control of their own devices and data.

**Launch status — BLOCKED.** The owner requires the original monitoring, last-activity and temporary app-blocking capabilities. An ordinary consumer Play release has no established compliant path for this combination. Play restricts monitoring another adult even with permission [1]. The Android package suspension API requires device or profile management authority or an appropriate delegation [2]. Usage access grants observation capabilities, not enforcement [3]. Restricted features remain required. A mock, an in-app pause screen, a hidden switch, a consent checkbox, an accessibility workaround or a different distribution link cannot close this gap.

**Recommendation.** Start the P1 and P2 feasibility reviews alongside S01. Establishing an incompatible store policy early can save substantial development effort. The late formal gates prevent release without evidence.

**What can proceed.** Build the foundations, private device measurements with test fixtures, consent enforcement, support workflows, challenges, competition, recovery and operational controls. Exercise the restricted data paths with synthetic records and fakes in isolated tests. Only the late capability gates may connect real peer telemetry or cross-app enforcement. A policy rejection leaves the affected step and release blocked. Changing scope requires a written owner decision and a revised PRD.

### Reading the decisions

- **Confirmed** means stated in the supplied blueprint or the owner's follow-up. Current instructions and explicit clarifications take priority over draft alternatives.
- **Architecture** means a technical choice made here within the requested stack. Record the choice once in the repository. A change requires impact analysis and owner approval.
- **Working rule** means a proposed value or interpretation where the source gave none. The rule register below controls how to use these values. Examples in the source are never defaults by accident.
- **Open** means an external fact, approval or operating commitment is still missing. No coding agent can manufacture evidence. A named gate prevents use of the affected path.
- **Limitation** means a property that the implementation cannot promise. **Recommendation** means advice that does not expand product scope.

### Confirmed journeys and boundaries

- Join a trusted group | User-visible contract: Creator sets capacity. A name and password permit a request. Only the leader can approve and only if room remains. | Failure that must be prevented: Guessing a name reveals a roster or two approvals take the final place.
- Ask for help | User-visible contract: The doer chooses helpers, apps, actions, frequency, duration and conditions. Helpers can rotate with availability. | Failure that must be prevented: Membership or rotation silently grants observation rights.
- Intervene gently | User-visible contract: First distraction gets a reminder, repetition gets a friend's nudge, persistence alerts the partner and a serious violation can trigger an authorized temporary block. | Failure that must be prevented: One noisy signal triggers four effects, coercion or an unstoppable restriction.
- Recover | User-visible contract: Offer voluntary breathing, a prompt after wasted time and another after excessive use. Offer focus after a lapse. Preserve the option to decline. | Failure that must be prevented: Shame, forced activities, duplicate prompts or invented verification.
- Complete goals | User-visible contract: Track dated instances, activity, a daily checklist, a feed, edits and streaks using the person's local day. | Failure that must be prevented: Device time or a timezone change mints duplicate credit.
- Verify a challenge | User-visible contract: Choose conditions, stakes, deadline, participants and evidence. Accept or decline. Submit a photo, screenshot or ≤10 s video, or use a log rule. | Failure that must be prevented: Client awards itself a win, evidence leaks or two judges settle a result.
- Decide a result | User-visible contract: A friend views once and passes or fails. After 12 hours without a decision it passes as **unreviewed**, for partial competitive credit. Separately clear the section every 12 hours. | Failure that must be prevented: A cleanup removes a pending case or an unreviewed pass appears verified.
- Contest a result | User-visible contract: An administrator can use decision history, timestamps and written statements only. Never save proof for an appeal. | Failure that must be prevented: A backup, notification, thumbnail or admin portal becomes a second proof store.
- Compete | User-visible contract: Weekly game-like rankings reward more passed challenges and less daily screen time. Include pairs, teams, XP and badges. | Failure that must be prevented: Missing data looks like perfect discipline or duplicate jobs change the winner.
- Stay connected | User-visible contract: Group chat, reminders, nudges, reactions and synchronized rituals support friendships and couples. | Failure that must be prevented: Removed members continue to receive private updates.
- Leave safely | User-visible contract: Withdraw permission, leave, transfer ownership or disband, then delete the account. Deleted challenge participants display as [Deleted User]. | Failure that must be prevented: Private data survives in jobs, local caches, media or a restored database.

Contracts and the four intervention stages have MVP priority. Rankings are the main reason to return. Verified growth, shared routines, helper sustainability and recovery form the other product pillars. An MVP demonstration cannot waive a release requirement. There is no authorization for payments, subscriptions, money-like stakes, a public social network, iOS, ads or a new business model. The unnamed step-count trial and the competitor observation are hypotheses, not market evidence.

### Conflicts resolved before sequencing

- Manual media deletion during development versus view once | Resolution in this edition: Use fake objects in early tests. No real evidence enters a user-facing environment until single redemption, confirmation, expiry and purge pass together.
- Deleted evidence versus appeal | Resolution in this edition: Owner decision binds every role, including admins. If the remaining record is inconclusive, mark the case insufficient and apply the documented outcome rule.
- Review versus cleanup | Resolution in this edition: A per-submission deadline controls the decision. A separate sweep changes list visibility only.
- Auto-pass versus verification | Resolution in this edition: A separate outcome reason survives every projection, share and dispute. Partial credit is visible.
- One scheduler versus distributed locking | Resolution in this edition: Start with one scheduler. Use transaction locks, unique work keys and fenced retries from its first real job. Prove two workers before scaling.
- One zone versus local midnights | Resolution in this edition: A single-zone fixture is fine for a demo. The production model records the applicable zone and date from day one.
- Ownership versus delegation | Resolution in this edition: Owner permissions and narrow, revocable grants are different authorization paths. Membership alone never grants either.
- Single timeout versus a queue | Resolution in this edition: A unique active lease stays the invariant. Later queueing can delay an authorized request, never extend authority.
- Early admin shortcut versus hardening | Resolution in this edition: No live admin before independent authentication, MFA, network allowlisting, case scope and audit.
- Engagement versus wellbeing | Resolution in this edition: Use a short weekly result, bounded prompts, quiet hours and dismissals. Never optimize screen time inside the app as a success measure.

### Evidence and completeness

The attached 21-part blueprint is the product input. Part 21 lists eight counts (9, 15, 14, 23, 6, 12, 17 and 43) but lacks the expandable entries. This edition covers what is present in Parts 1–21. The package preserves the source bytes and maps individual sections to steps. Unseen entries cannot be certified. No earlier implementation, brand, prototype, database or third-party account is assumed. If the target repository already contains a different stack, inventory it and stop before replacing anything.

### Binding owner clarifications

1. All original core features remain mandatory. Preserve the full feature set and block release pending policy and device evidence. The five named candidates remain individually optional.
2. Once proof is deleted, an administrator can use only decision history, timestamps and written statements. Do not retain any proof for dispute handling.
3. An unanswered challenge passes after 12 hours with the label **unreviewed** and **5 competitive points** when counted. A verified pass earns **10**. Score at most **three wins daily**. Lower usage can earn **up to 30** per day. Missing data never means zero minutes.
4. Every other proposed product default requires explicit owner approval before the affected step. Choosing the best three, the exact usage curve, day attribution, XP and badge rules are examples of choices still requiring approval.

### Decision register

Every row below starts **OPEN**. These are proposed decisions, not adopted requirements. Each appears inside the first prompt that needs it. The coding agent may ask for several related approvals together but may not infer any. An option also needs explicit selection.

- **D01**
  - First use: S10
  - Proposal requiring approval: **Audience and account entry**. Start with adults 18+ in invite-based friend and couple circles. Self-declare adult eligibility without retaining birth date, accept versioned terms, register by verified email and password, choose a display name (1–50 characters) and IANA timezone. No public lookup. Require an audience, region and child-safety review before real users.
- **D02**
  - First use: S18
  - Proposal requiring approval: **Membership**. Allow multiple circles. Creator starts as sole leader and owner. Capacity 2–20 includes leader. Normalize names globally (trim, Unicode NFKC, casefold, 3–48 characters). Invitation secret 12–128 characters stays valid until leader rotates it. One pending request per person per circle, expires in 7 days. Leader can reject or remove, requester can withdraw. Rotation cancels open requests. Transfer requires active successor acceptance. Disband closes membership and cancels unsettled work.
- **D03**
  - First use: S15
  - Proposal requiring approval: **Time and edits**. Use a server clock and effective-dated IANA zone. Schedule a zone change after the current competition week, at most one pending change. Never reopen credited dates. If a change overlaps dates, freeze prior credits and resume at the first unused date. No backdating. Today uses the user zone, edits are allowed strictly before logged_at + 24 elapsed hours. Preserve the original date. Confirm the travel gap and communicate it before changes.
- **D04**
  - First use: S27
  - Proposal requiring approval: **Personal growth**. A private goal has title 1–100, positive daily target 1–10000, unit count or minutes, and starts today. Target changes apply next day. One instance per local date. Sum live integer logs toward target. Today shows a checklist and a private chronological activity feed. Reaching the target keeps the day. A missed closed day resets the per-goal streak. An unfinished today does not break yesterday’s streak. No XP for ordinary logs.
- **D05**
  - First use: S22
  - Proposal requiring approval: **Notifications**. In-app inbox plus opt-in push by category for membership, support, challenges, chat and rituals. Default push off. Quiet hours 22:00–08:00 recipient local time. Leave reminders in inbox and discard stale pushes. Generic lock-screen wording. Inbox read status is private. No chat read receipts.
- **D06**
  - First use: S17
  - Proposal requiring approval: **Moderation and restricted contact**. Require terms before user-generated content, in-app reporting and person blocking. A block prevents mutual visibility of personal contributions and direct interactions, revokes both directions of support, suppresses notifications and closes affected peer reviews as void. Preserve safety reporting, minimal leader administration and exit. Cases go to assigned moderators. If unresolved, escalate within 24 h. No proof copy in reports. Approve the moderation owner, escalation and legal reporting procedure before live content.
- **D07**
  - First use: S25
  - Proposal requiring approval: **Group communication**. Text-only group chat 1–2000 characters, current members only, history since current join. Sender may remove their own message. Allow one reaction per member per message from heart, clap or thumbs-up. No direct chat, ordinary voice messages, uploads or read receipts. Retain a content-free tombstone for synchronization until purge.
- **D08**
  - First use: S32
  - Proposal requiring approval: **Grants**. The doer offers one named helper in one circle a contract. Helper accepts the exact version. Separate scopes for total, named app, last used, unlock indicator, active indicator, reminder, nudge, partner alert and timeout. Everything off initially. Set an expiry up to 30 days and explicit app, conditions, duration and caps for timeouts. Either party can revoke instantly. Editing revokes the old version. Hidden apps override grants. No automatic renewal.
- **D09**
  - First use: S34
  - Proposal requiring approval: **Helper rotation**. Opt-in daily availability per circle. At doer-local midnight or helper withdrawal, choose the available accepted helper least recently assigned to this doer, then lowest current workload, then stable member ID. Maximum two doers per helper per day. No helper is valid. Assignment expires at the next boundary and never conveys permission.
- **D10**
  - First use: S35
  - Proposal requiring approval: **Screen time and activity**. One designated Android device at a time, rebind at the next local day. Use the union of observed unlocked foreground intervals for user-facing apps, including study and work, excluding system UI, launcher, lock screen and this app. Hiding suppresses detail. Total sharing needs separate consent and disclosure that totals include hidden use. Last used = latest foreground event, unlocked = last keyguard-hidden proxy, active = last screen-interactive event. Show separately with source and freshness. Request foreground refresh and best-effort 15-minute background refresh. Mark stale after 30 minutes. No interpolation across unknown gaps.
- **D11**
  - First use: S38
  - Proposal requiring approval: **Intervention pacing**. Doer chooses a daily distraction budget per named app (5–480 min). A new crossing at budget, +10, +20 and +30 observed minutes permits respectively one reminder, a helper-authored nudge, a partner alert and a temporary timeout request. Minimum 10 elapsed minutes between stages. Require fresh observations and current grants. No catch-up burst or fabricated friend message. Missing grant skips that effect. Dismiss suppresses the episode for the day. Quiet hours apply. Reset at doer midnight.
- **D12**
  - First use: S37
  - Proposal requiring approval: **Support limits and queue**. Doer selects lower caps within ceilings of 3 nudges and 2 timeouts received per day across all helpers and circles, 5 nudges sent per helper day and 1–30 minutes per timeout. Manual override ends a timeout immediately. One active timeout per doer/app. Initially reject overlaps. Full queue admits one waiting request per doer/app for up to 5 minutes, FIFO, never auto-renew. Revalidate everything and debit once on activation. Expire at midnight or earlier grant expiry.
- **D13**
  - First use: S42
  - Proposal requiring approval: **Recovery**. Offer a dismissible recovery choice after a distraction lapse, failed goal or excessive daily usage (user threshold 15–720 min, suggested 60). At most one automatic prompt per day. Breathing is voluntary anytime, 5 cycles × (4 s in + 6 s out), no holds. Focus defaults to 20 min with cancel. Keep sessions device-private, unverified and unscored. Do not make medical claims.
- **D14**
  - First use: S44
  - Proposal requiring approval: **Challenge configuration**. Current members invite one or more other members in one circle. Creator is the single human reviewer for each invited participant. One independent result per participant, multiple can pass. No self-review. Conditions 1–500 characters, optional nonfinancial stakes text up to 140, deadline 5 minutes–30 days ahead. Immutable after first invite. Each challenge uses either a binary daily log rule or manual proof. Decline is terminal. Unaccepted invites and accepted attempts with no eligible submission expire at the deadline. No failed-attempt retry. Loss of eligibility voids pending work.
- **D15**
  - First use: S46
  - Proposal requiring approval: **Proof intake and viewing**. Accept JPEG/PNG up to 8 MiB and 20 MP or MP4 H.264 up to 25 MiB and 10.000 seconds. One item per attempt. Permit replacement of invalid media before deadline. Require server-validated ready media linked before deadline. The 12-hour timer starts at the waiting-state commit. One non-resumable authorized stream. Confirm on first rendered frame. Deny a second open even if the response was lost. Purge after confirmation, interrupted lease expiry (60 s), revocation or resolution, whichever comes first. Purge unattached ready media after 15 min or at the submission deadline if earlier. Unopened proof becomes inaccessible at the 12-hour review deadline even if a worker is late. No alternate evidence retention. An interrupted review may be disputed.
- **D16**
  - First use: S44
  - Proposal requiring approval: **Log verification**. At acceptance bind one privately owned daily goal of the required unit. A qualifying result requires the approved quantity from distinct live post-acceptance logs on one local day before the deadline. A log can count toward one competitive attempt. Finalize after the last eligible edit window closes, using immutable event times and current revisions. No quantity disclosure to friends. Missing evidence fails. Deletion or correction triggers a compensating reevaluation, never a second award.
- **D17**
  - First use: S53
  - Proposal requiring approval: **Appeal and cleanup**. Participant or reviewer may dispute a settled pass, unreviewed pass or fail once within 48 hours. Open cases keep credit provisional until closed. Invite both sides to respond for 24 h, then assign an independent admin with a 48 h review target and overdue escalation. Allow each side one text statement up to 1000 characters. Assigned admin can uphold, reverse for documented error, or mark insufficient and keep result. A reversal to pass without independent verification earns unreviewed credit. Never reinstate deleted media. Every 12 hours hide terminal items from the main list, preserve history, active reviews, disputed records and appeal links.
- **D18**
  - First use: S56
  - Proposal requiring approval: **Ranking details**. Use the best three eligible passes per person per local date per circle (verified first, then qualification time then ID). Manual credit belongs to submission day, log credit to qualifying day. Full observed days earn floor(30 × max(0, 360 − minutes) / 360) using exact observed seconds. Incomplete or withheld days contribute no usage bonus and display unavailable. No failure penalty or difficulty multiplier. Circle-local competition labels use each member’s Monday–Sunday dates. Show dense ranks and ties. Display a progress bar to the 60-point daily cap, without named tiers. Individual eligibility starts on joining. Freeze membership for pairs and teams at the earliest participating member’s Monday boundary. No global board.
- **D19**
  - First use: S56
  - Proposal requiring approval: **XP, teams and week close**. Award 10 lifetime XP for each counted verified win and 5 for each counted unreviewed win. Badges for first and tenth verified counted wins, recalculated on correction. XP and badges survive the weekly reset. Users opt in to one roster per circle/week. Pair size 2, team size 3–10. Leader proposes, members accept. Compare mean points across the locked roster within each format. Missing members contribute zero. Show provisional history until all member weeks close and dependent reviews, appeals and edits settle. Correct history by revision.
- **D20**
  - First use: S62
  - Proposal requiring approval: **Shared rituals**. Independent synchronized routines for 2+ consenting circle members. Allow participants to withdraw from future occurrences and the organizer to cancel a series. Organizer chooses a title, 5–240 min duration, start within 30 days and one-time or weekly recurrence up to 8 occurrences in organizer timezone. One UTC window per occurrence. Skip nonexistent local times and use earlier offset for repeated times. Cancel future occurrences on organizer exit. Self-check during active window, no proof, scoring or automatic device control.
- **D21**
  - First use: S10
  - Proposal requiring approval: **Retention and deletion**. Proposed maximums for a non-production design pending privacy review. Purge pending registrations and expired email-verification challenges within 24 h. Raw device events stay on device for ≤48 h. Daily usage and inbox 30 d, group content 90 d, private goal history until deletion, soft-deleted content hidden immediately and purged in 30 d. Challenge, ranking, grant and safety history 180 d, minimized audits 180 d, application logs 14 d, backup expiry 35 d. Keep accrued progression as account state. On deletion deny access immediately, purge live identifiers and data within 24 h, remove private objects immediately and replay erasures before any restore. No proof backups. Approve regional, legal and deletion obligations before collecting real data.
- **D22**
  - First use: S67
  - Proposal requiring approval: **Operating targets**. Proposed staging envelope 100 concurrent authenticated users, 200 sockets, 30 requests/s for 15 minutes. p95 reads ≤350 ms and writes ≤600 ms excluding media transfer, <0.5% unexpected 5xx, due work p99 ≤60 s after due time, API recovery ≤60 min, database recovery point ≤15 min. Require a named owner, approved region, provider budget, incident rota and service objectives before production provisioning.
- **C1**
  - First use: O1
  - Proposal requiring approval: **Thank-you moment**. Select explicitly. One “That helped” per delivered helper message, doer only. Send a private warm acknowledgment that names the type of help without exposing device activity.
- **C2**
  - First use: O2
  - Proposal requiring approval: **Friend voice note**. Select explicitly. One opt-in helper audio note per active blocking contract, AAC in MP4 up to 10 s and 2 MiB. Play by tap on the authorized blocking screen. Purge after first use, revocation or 24 h. No automatic playback.
- **C3**
  - First use: O3
  - Proposal requiring approval: **Kind comeback**. Select explicitly. After a missed goal show the three best kept dates of the last 30 days, ordered by completion ratio then recency. Offer half the current target rounded up, minimum one, as an optional personal recovery target without changing official credit.
- **C4**
  - First use: O4
  - Proposal requiring approval: **Recap card**. Select explicitly. Use a separate 14-local-day round, count days when all active personal goals were kept with at least one due goal, and count distinct delivered supports. Show personal preview and redact helper identities unless separately approved. Share by explicit action only.
- **C5**
  - First use: O5
  - Proposal requiring approval: **Real-life reward**. Select explicitly. A doer and helper agree on a call, walk or chai. Unlock once after 7 distinct kept days within 14 local days from acceptance, using all due goals and at least one due goal. No money, bookings or automatic contact.

---

## PART 2 - TECHNICAL ARCHITECTURE (BINDING)

### Binding technical choices

Keep **Kotlin, Jetpack Compose, Python, FastAPI, PostgreSQL, Alembic and REST**. Add a WebSocket for committed changes. Use a modular monolith plus worker processes from the same Python distribution. A single relational transaction can cover participation, a result, credit and its outbox event. Independent services would need a cross-service consistency protocol at exactly the most sensitive boundary.

- **Android**
  - Selection and purpose: Single activity, Compose Material 3, typed Navigation Compose, lifecycle ViewModels, Hilt with KSP. Proposed minSdk 29, compile/target 37 on stable compatible tools.
  - Tradeoff or verification: Lower OS versions excluded for usage-event semantics. Verify stable SDK, Play requirement [4], Android Gradle Plugin, Kotlin, Compose compiler, JDK and device matrix at build and submission. No preview dependency.
- **Data on Android**
  - Selection and purpose: OkHttp, Retrofit with Kotlin Serialization, Room, Preferences DataStore, Android Keystore with AES-GCM, WorkManager, Coil for non-proof assets only if needed. Media3 for transient playback.
  - Tradeoff or verification: Room holds account-scoped minimal records. Encrypt sensitive columns and exclude from backup. No offline sensitive shared history, plaintext credentials or unencrypted queued proof. DataStore stores preferences only.
- **Backend**
  - Selection and purpose: Supported Python 3.12 patch, FastAPI, Uvicorn ASGI, Pydantic v2 and settings, SQLAlchemy 2 async with psycopg 3, Alembic and PostgreSQL 17. uv lockfile.
  - Tradeoff or verification: Lock compatible versions at first use. Async network and database I/O, bounded threads for blocking SDK calls, isolated processes for CPU-heavy or untrusted files [10,11]. No nested event loops.
- **Identity**
  - Selection and purpose: First-party verified email, Argon2id via argon2-cffi, PyJWT with cryptography and asymmetric RS256 access tokens, opaque rotated refresh tokens. Amazon SES via a mail port, Mailpit locally.
  - Tradeoff or verification: No mobile client secret or homegrown token crypto. Independent workforce OIDC with MFA and private admin ingress. Separate issuer, audience and session class.
- **Work and cache**
  - Selection and purpose: PostgreSQL outbox and job tables, one scheduler process with distributed transaction locks, separate workers. Upstash Redis over TLS for distributed limits and ephemeral fan-out via Redis Pub/Sub using persistent connections.
  - Tradeoff or verification: Validate chosen plan supports required scripts, subscriptions, latency and region. Local Redis for tests. PostgreSQL remains authoritative. No durable jobs, grants, monetary value or scores in cache.
- **Delivery**
  - Selection and purpose: Native OkHttp WebSocket, FastAPI WebSockets, Firebase Cloud Messaging HTTP v1 via server adapter.
  - Tradeoff or verification: WebSocket and push can drop or reorder. REST snapshots and cursors repair gaps [9]. No Expo, Firebase database or alternate identity authority.
- **Evidence**
  - Selection and purpose: Amazon S3 private, encrypted, unversioned disposable objects with no replica or backup. Separate quarantine and sanitized keys. Restricted ffprobe/FFmpeg and Pillow worker.
  - Tradeoff or verification: Presigned uploads are reusable [17]. Conditional writes and immutable sanitized output prevent substitution. Signed reads terminate at a live authorization gateway. Disable CDN caching for private media and invalidate any configured edge path.
- **Delivery and operations**
  - Selection and purpose: Docker Compose locally. GitHub Actions with OIDC, Terraform, Amazon ECS Fargate services behind TLS ALB, RDS PostgreSQL, Secrets Manager/KMS, CloudWatch and OpenTelemetry. Sentry for sanitized Android crash reports.
  - Tradeoff or verification: Selected infrastructure is a recommendation for this stack. Region, spend and credentials require owner authorization. No cloud provisioning in design work. Staging and production have separate accounts, secrets, buckets and databases.
- **Verification**
  - Selection and purpose: JVM JUnit, kotlinx-coroutines-test, Turbine, MockWebServer, Compose tests, Android instrumentation, Macrobenchmark, LeakCanary debug. pytest, HTTPX, real PostgreSQL/Redis via Testcontainers, S3-compatible fixtures plus gated staging S3, Schemathesis, k6, Maestro.
  - Tradeoff or verification: Mock clocks, email, push and platform adapters in isolation. Real integrations have independent release gates. No SQLite substitution for PostgreSQL RLS or lock tests.

Pin exact versions, checksums and transitive locks in the repository. Each prompt names the dependency it first needs. Check licenses, supported releases, security advisories and compatibility before adding it. Record incompatibility as a blocker rather than silently picking a different stack.

### Repository contract

Use existing equivalents when present and record the mapping. All paths in the prompts are relative to the target repository. A domain path includes its matching unit and integration tests. Add a migration only for a schema change.

```text
PROJECT_CONTEXT.md          scope, rule IDs, decision status, owners, external gates
ARCHITECTURE.md             dependency direction, layout, version locks, ADR index
DATABASE_SCHEMA.md          tables, invariants, RLS matrix, indexes, revisions
API_CONTRACTS.md            operations, auth, errors, events, fixtures, compatibility
SECURITY_REQUIREMENTS.md    threats, trust boundaries, retention, admin and controls
IMPLEMENTATION_STATUS.md    ordered evidence, exact blockers, inputs and next action
TESTING_STRATEGY.md         commands, environments, regression matrix and fixture policy
CHANGELOG.md                implemented changes and migration or rollback notes
docs/decisions/             dated owner decisions with scope and evidence reference
contracts/                  openapi.json, examples, event and error fixtures
android/                    settings.gradle.kts, version catalog, wrapper, app/
android/app/src/main/       AndroidManifest.xml, kotlin/<namespace>/{core,feature}/
backend/                    pyproject.toml, uv.lock, alembic.ini, migrations/versions/
backend/app/                main.py, core/, domains/<name>/, jobs/, adapters/, admin/
backend/tests/              unit/, integration/, contracts/, security/
ops/                        compose/, terraform/, dashboards/, runbooks/
quality/                    e2e/, performance/, fixtures/, verification manifests
scripts/                    repeatable local and CI checks
.github/workflows/          pull request, staging, protected release
```

**Android** uses PascalCase types, lowerCamelCase functions and properties, singular feature packages. Each feature owns Route, Screen, ViewModel, UiState, Action and repositories as needed. The app graph injects interfaces. Features depend on core or stable domain interfaces. Keep one Gradle app module initially and enforce package boundaries. **Python** uses snake_case packages, plural SQL tables and singular service types. Domain routers depend on schemas and services. Services own transaction boundaries and call repositories or narrow sibling ports. Repositories never commit. No SQL in UI, route-specific permission bypass, cross-domain private table access or screen-to-screen repository mutation.

### Client behavior contract

1. A route takes opaque IDs, reads a ViewModel, collects StateFlow with lifecycle awareness and renders immutable sealed loading, empty, data, stale or error states. Hoist actions. Scope a ViewModel to the appropriate navigation entry. Reset the entire protected back stack and caches on identity change. Resolve deep links after sign-in and a fresh resource check.
2. Follow the Compose state lifetime guidance [7]. Keep ephemeral visual state in remember, save small non-sensitive inputs in rememberSaveable or SavedStateHandle and reconstruct business state from Room or REST after process death. Never put tokens, evidence or private payloads in bundles. SharedFlow is for expendable effects. Persist consequential pending work and acknowledge it by ID. Use keyed LaunchedEffect for composition-bound work and DisposableEffect for listeners, players and observers. No side effects on recomposition.
3. Use viewModelScope, lifecycle-bound collection and CoroutineWorker. Main renders, IO handles blocking I/O, Default handles CPU work. Inject dispatchers and clocks. Use structured coroutineScope, explicit supervision only for independent failures, cancellation propagation, Mutex or atomic updates for shared state and unique work names per account. Avoid GlobalScope, Activity references in long-lived objects, unbounded collectors, forced non-null assertions and broad catches that swallow cancellation.
4. Use keyed LazyColumn and LazyRow, paging, insets, dynamic type, TalkBack order, content labels, high contrast, 48 dp targets, reduced motion and a non-colour indication of status. Test dark mode, large fonts, rotation, app backgrounding, activity recreation and true process termination separately.
5. Room is a local projection. Generate a durable mutation key before send. Show reversible pending state for ordinary logs and messages only. On a conflict reload authority and reconcile by key. Never show approval, credit, intervention, evidence access or consent expansion optimistically. Withdrawal suppresses locally at once. Offline withdrawal must say “pending server confirmation” and retry first. No fresh peer data or active enforcement while authority is uncertain.

### Server and identity contract

Use request-scoped AsyncSession and a separate session for every concurrent task [11]. An explicit transaction begins before any actor-bound SQL. Acquire pooled connections late and release on all exits. No network call in a transaction. Validate JWT algorithm, signature, trusted kid, issuer, audience, type, subject, sid, jti, issued-at, expiry and not-before with ≤30 s leeway [13]. Require a live active session and account on every protected request, WebSocket subscription and sensitive action. Revoke by session or account version. Never derive effective roles from an old JWT.

Access lifetime 10 min. Use 256-bit random refresh secrets, keyed digests, absolute 30-day family lifetime and one-use rotation under row lock [14]. Reuse revokes the family and invalidates sockets. Serialize Android refresh with a process-wide injected coordinator. A lost refresh response forces reauthentication. Never automatically resubmit the old refresh token. Store only encrypted refresh state with a Keystore-protected key [8]. Wipe on key invalidation, logout, account switch or revocation. Use a bounded Argon2id pool with at least the OWASP floor [15], initially 64 MiB, three passes, parallelism one, benchmark before tuning. Passwords 15–128 characters, no silent truncation or normalization. Normalize email by trimming and lowercasing, then enforce database uniqueness. Six-digit one-use email OTPs are purpose-bound, keyed-digest only, expire after 10 min, five attempts, 60 s resend cooldown. Generic recovery returns 202. A reset consumes a separate short-lived grant and revokes all sessions.

**Distributed admission defaults** are engineering safeguards, subject to measured tuning. Apply atomic Redis scripts with TTL to both hashed actor/target and trusted ingress address buckets. Login 5 failures per account and 30 attempts per IP per 15 min. OTP send and reset 3 per address per hour, 10 per IP per hour. Verify 5 per challenge and 20 per IP per 15 min. Join 5 per actor and 20 per IP per 15 min. Nudges and timeouts 5/min per actor and target, reactions 30/min, upload grants 5/min and 30/day, messages 30/min, public fallback 60/min/IP and authenticated baseline 120/min/actor. Cap sockets and stream bytes. Deny expensive writes with 503 if shared admission fails. Preserve revocation, exit and deletion via a separately bounded database safety path. Daily business limits still require database transactions.

### Authorization matrix

- Account, goals, logs and private daily feed | Permit only: Active owner | Mandatory check at access: Session subject matches owner. A challenge evaluation gets a narrow eligibility result.
- Join request | Permit only: Requester for own request, current leader for decision | Mandatory check at access: Valid invitation for request, pending state and locked capacity on approval.
- Roster, chat, rituals, standings | Permit only: Current eligible member | Mandatory check at access: Circle match, current membership period, block filters, audience and minimum necessary fields.
- Consent and monitoring | Permit only: Doer controls disclosure, exact accepting helper receives permitted projection | Mandatory check at access: Live version, named scope, app, recipient, time, hidden fields, contact safety and capability gates.
- Intervention or timeout | Permit only: Qualified helper or narrow authorized service | Mandatory check at access: Above plus stage, caps, assignment if required and a live device capability.
- Challenge and evidence | Permit only: Invited participant manages own attempt. Assigned reviewer alone may redeem its media. | Mandatory check at access: Current membership, attempt, purpose, waiting state, expiry, single redemption and no contact block.
- Appeal or safety case | Permit only: Parties see scoped submissions. Only assigned admin may decide. | Mandatory check at access: Workforce session, MFA, allowlisted ingress, no self-review, read/write audit, no evidence access.
- Job or maintenance | Permit only: Named worker role | Mandatory check at access: Narrow procedure or resource-scoped RLS with rechecked current conditions. No global bypass.

### Wire and recovery contract

Prefix REST with **/v1**. Paths in steps are relative to it unless explicitly internal. Use documented UUIDs, UTC RFC 3339 timestamps, ISO local dates, IANA zones, integer durations with units, lower_snake_case keys, stable enum strings, bounded request sizes and explicit nullability. Pydantic rejects unknown input, nonfinite numbers, overlong strings and invalid bounds. Kotlin tolerates additive response fields and treats unknown safety states as unavailable. OpenAPI generated from FastAPI plus golden JSON examples binds both sides. Breaking behavior requires a new major version and an approved transition.

- Detail returns a typed resource with id, version and allowed fields. Lists return `{items,next_cursor,server_time}`, 20 default, max 50. Opaque integrity-protected cursors bind actor, filter, sort and expiry. Sort by immutable timestamp and ID or per-stream sequence. An expired cursor triggers an authorized full snapshot. ETag/If-Match on versioned changes. Stale domain version maps to 409 with a stable code.
- Return 200 read or update, 201 create, 202 accepted, 204 empty, 400 malformed, 401 invalid identity, 403 visible forbidden action, 404 absent or concealed, 409 conflict, 410 spent capability when safe to reveal, 413 oversize, 415 unsupported type, 422 invalid input, 429 with Retry-After and 503 unavailable. Errors use `{"error":{"code":"revision_conflict","message":"Reload this item.","request_id":"…","fields":[]}}`. Never leak rejected values, SQL or stack traces.
- Domain mutations carry a stable UUID Idempotency-Key bound to actor, operation, scope and canonical payload digest. Insert its record and all effects together. Same request returns the same authorized resource, changed payload gets 409. Reauthorize before replay. Keep dedupe records ≥72 h and domain uniqueness permanently for retained effects. Never replay tokens, passwords, signed URLs or consumed streams. Authentication uses one-time state, bounded attempts and no automatic retries. Log creation also has a unique client_uuid.
- OkHttp defaults to connect 5 s, read 15 s, total 25 s. Disable implicit write retries. Safe reads and expressly idempotent commands allow at most three attempts with full jitter from 0.5 s to 8 s, respecting Retry-After, cancellation and deadlines. Retry transient transport, 408, 429 and 502–504 only. Handle one coordinated 401 refresh if replay is safe. Media transfer uses a separate no-auth client, host allowlist, no cross-host redirects and a bounded 90 s call. Unknown results are reconciled before another action.
- Event hint `{event_id,stream,seq,kind,resource_id,version,occurred_at}` contains no sensitive text. Commit outbox first. Authorize each recipient at delivery. Deduplicate IDs and discard stale versions. Recover gaps with REST. Use a per-scope transactional sequence or snapshot cursor, never a pre-commit global ID as evidence of commit order.

### Relational design and delivery guarantees

Use UUID primary keys, non-null FKs where logically required, named constraints, UTC timestamptz, date for civil days, integer units, versions and explicit enum checks. Use composite (circle_id, id) foreign keys to prevent cross-circle references. Index referencing columns and current access paths. Separate principals from deletable account data so a random, non-identifying tombstone can preserve challenge relationships. Never store binary proof in PostgreSQL. Reserve JSONB for bounded versioned event envelopes and configuration, never the only copy of a role, quota or relationship.

- PostgreSQL READ COMMITTED with locked guards for contested transitions. Acquire ordered resource locks consistently across HTTP, deletion and workers. Order by account IDs, circle, membership, contract, owner aggregate, attempt, media, balance and outbox. Lock multiple keys in ascending order. Re-read state and database clock after waiting. Use compare-and-swap versions for ordinary edits. Retry entire deadlock or serialization victims only when idempotent, with bounded jitter. Never repeat an external action inside a transaction.
- Every sensitive table has ENABLE and FORCE RLS, fail-closed USING and WITH CHECK, role-specific grants and actor context set transaction-locally by the server. Use a separate migration owner and non-owner, non-superuser roles without BYPASSRLS [12]. Resolve recursive membership via narrowly audited functions with fixed search_path, no dynamic SQL, public EXECUTE revoked and an isolated read capability. RLS supplements service authorization. Test direct SQL as real runtime roles including missing context, stale grants and pooled reuse.
- Maintain one Alembic head, named parent, reviewed SQL, blank and populated upgrade, safe downgrade and re-upgrade or documented restore rehearsal for irreversible work. Separate expansion, application rollout, resumable chunked backfill, verification and later contraction after rollback horizon. Set DDL lock timeouts and isolate concurrent index operations. Verify constraints and query plans on representative data. Use Alembic check plus explicit RLS, trigger and function catalog comparison [16]. No schema creation at app startup.
- Workers claim durable work with SKIP LOCKED, unique operation keys, expiring leases and fencing tokens. Guard final effects transactionally. A scheduler uses a transaction-scoped advisory lock per bucket and a unique due record. External effects are at-least-once with deduplication, never a blanket exactly-once claim. Use bounded exponential retry, dead letters and audited redrive. On SIGTERM stop intake, drain, rollback unfinished work and release leases by expiry.
- Pool budget = sum over replicas × processes × (pool size + overflow), including jobs and admin, plus migrations and reserved connections. Start with 5 + 0 per process and 3 s acquisition timeout, keep ≥25% of capacity free. Instrument wait time and fail load checks before exhaustion. Never hold a session per socket. Batch related reads with select-in or projection queries. Track query counts and EXPLAIN (ANALYZE, BUFFERS) on safe staging fixtures.

### Operational boundaries

Log request_id, pseudonymous user_id and circle_id, route template, latency and status even on errors. Null unavailable fields. Separate access-controlled immutable audits from ordinary diagnostics. Exclude tokens, raw usage, contacts, media, message text, secrets, signed query strings and SQL parameters. Capture unexpected task exceptions, roll back and terminate an unsafe process for supervised restart. Alert on elevated 5xx, job failures or age, pool pressure, socket drops, deletion backlog, authorization anomalies and crash regressions. Test redaction and alert delivery.

Keep media outside database backups. Encrypt database backups and test point-in-time restoration [18] with a separately protected erasure journal and pre-traffic re-deletion. Release via immutable digest, one migration runner, staged compatibility window, health checks, rollback to a compatible image and feature kill switches. Mobile rollback requires halting rollout and a forward fix. Older installations must remain safe.

### Device scheduling and platform policy

Prompt for notification permission at a user-initiated moment on API 33+. Handle denial without blocking core functionality. Use best-effort unique WorkManager jobs, never as an exact timer. The server owns review deadlines and periodic sweeps. Avoid foreground services for passive monitoring. A future genuinely user-visible ongoing task would first need a declared type, permissions, notification, allowed start context, current policy review and architecture approval [5,6]. Do not assume exemption from Doze, force-stop or manufacturer battery restrictions.

---

## PART 3 - SYSTEM DEPENDENCY MAP AND DATA/STATE MAP

### Three different forms of authority

- Android intent | Through: ViewModel → repository → authenticated REST | Destination: FastAPI service | Contract: Android proposes a command, with a durable request ID.
- Service | Through: Authorization → scoped transaction → RLS and constraints | Destination: PostgreSQL | Contract: Commit the outcome and its event together, or neither.
- Committed row | Through: Outbox → worker → Redis/WebSocket or FCM | Destination: Recipient app | Contract: Hint only. Reauthorize REST fetch and reconcile local versions.
- Device | Through: Usage Access → local reducer → restricted adapter | Destination: Consent projection, recovery, ranking | Contract: Local signals are untrusted and incomplete. Peer delivery needs independent clearance.
- Membership | Through: Grant version → assignment → quota → time-limited lease | Destination: Support action | Contract: Every use depends on current access. Revocation cancels queued actions and future access.
- Proof | Through: Quarantine → validator → waiting attempt → single-use gateway | Destination: Reviewer | Contract: Private content never travels through chat, notifications or history.
- Result | Through: Credited revision → best three → daily score and XP → week → roster | Destination: Ranking UI | Contract: Recompute affected dates on reversal. Selection order determines displacement.
- Deletion | Through: Deny access → scoped purge jobs → provider acknowledgments | Destination: Erasure journal | Contract: Reconcile all stores and restores before completion.

### Data and state map

All keys below are additional to standard IDs, timestamps and constraints. Step prompts define write owners and focused migrations. A terminal record cannot be changed by a general PATCH.

- Principal | Relationships and key invariants: principals 1:0..1 users, users 1:N sessions, family 1:N refresh_tokens, user 1:N zone_periods | Authoritative transitions: pending → active → deleting → anonymous tombstone. Session live → rotated tokens or revoked family.
- Trust | Relationships and key invariants: circle 1:N membership periods, join_requests and ownership_offers. Unique active membership and exactly one active leader per live circle. | Authoritative transitions: pending → accepted, withdrawn, expired or rejected. Active membership → ended. Ownership handoff is atomic.
- Safety | Relationships and key invariants: user_blocks directed unique pair, reports and admin case assignments | Authoritative transitions: open → assigned → actioned or closed. Admin and app tokens never interchangeable.
- Communication | Relationships and key invariants: circle 1:N ordered messages. Message 1:N reactions. User 1:N inbox records and device bindings. | Authoritative transitions: pending local → committed → tombstone. Outbox pending → leased → delivered, retry or dead letter.
- Growth | Relationships and key invariants: goal 1:N effective revisions and dated instances, instance 1:N logs. Unique owner/client_uuid, goal/date, goal/streak state. | Authoritative transitions: Open day → kept or missed → corrected projection on valid revision. Soft deletion removes visibility immediately.
- Help | Relationships and key invariants: contract binds two current memberships, versioned scopes and rules. Assignment references a helper. Quota keyed by party, action and local day. | Authoritative transitions: offered → active → revoked, superseded or expired. Stage effects are unique by episode and threshold.
- Device | Relationships and key invariants: designated source → daily observation revisions → separately authorized projection. One lease per doer/app, bounded queue. | Authoritative transitions: unknown, partial, complete, stale or revoked. Requested → queued or active → canceled, overridden or expired.
- Challenge | Relationships and key invariants: challenge 1:N attempts. Attempt 0..1 eligible submission, 0..1 current outcome, N history revisions, 0..1 dispute. | Authoritative transitions: invited → declined, expired or accepted. Accepted → expired, waiting_review or evaluating_logs. Eligible → passed_verified, passed_unreviewed or failed. Ineligible pending → void.
- Media | Relationships and key invariants: intent and immutable sanitized asset → single grant → destructive cleanup task | Authoritative transitions: created → uploaded → validating → ready or rejected → claimed → confirmed or lease_expired → purged. Revoked or expired can go directly to purge.
- Competition | Relationships and key invariants: attempt revision → credit entries → member day → week. Separate lifetime XP, badges, teams and frozen roster members. | Authoritative transitions: provisional → settled → corrected revision. Rollover creates a fresh key without deleting the last week.
- Ritual | Relationships and key invariants: series 1:N invitations and occurrences, occurrence 1:N member check-ins | Authoritative transitions: invited → accepted or declined. Scheduled → active → closed or canceled. No score mutation.

**Architectural rule for later features.** Define narrow extension points for deletion handling, revocation, result projection, scoped notifications and authorization tests before adding consumers. In development an uninstalled projection records durable obligations. A release gate fails if any required handler is missing or backlog remains. Do not generate empty visible screens, pretend success, or call a future endpoint.

---

## PART 4 - ENGINEERING RISK ASSESSMENT

Risk priority combines consequence and likelihood for this design. Treat a privacy leak, score corruption, consent bypass or cap bypass as a release blocker regardless of frequency.

- Critical · policy conflict or impossible enforcement | Preventive mechanism: Keep peer monitoring and real app control disconnected until written clearance for the exact use and tested device authority. | Evidence or recovery: Inspect release manifest, network traces, policy artifacts and an ordinary unprivileged phone. If unresolved, no launch.
- Critical · coerced surveillance or stale grants | Preventive mechanism: Deny by default, live scope check, device override, contact block, minimal query projections. | Evidence or recovery: Revoke between enqueue and delivery, during a socket and before retry. Test non-disclosure across every path.
- Critical · IDOR or RLS leakage | Preventive mechanism: Server-derived actor, composite relations, security filters, separate DB roles and transaction-local context. | Evidence or recovery: Query as outsider, removed member, old session and next tenant on same pooled connection.
- Critical · credential theft or administrator abuse | Preventive mechanism: Strict JWT claims, refresh family reuse detection, MFA, allowlist and per-case access. | Evidence or recovery: Concurrent refresh, copied token, wrong issuer, MFA failure, audit inspection and key rotation.
- Critical · proof exposure or replay | Preventive mechanism: Isolated decode, digest binding, ephemeral private objects and one-time server stream. | Evidence or recovery: Race two viewers, replace upload, close midstream, inspect bucket, logs, caches and backups. Content already seen or externally recorded cannot be recalled.
- Critical · double resolution or award | Preventive mechanism: Single verdict transaction, fenced jobs, unique outcome revision and credit ledger. | Evidence or recovery: Race a vote, deadline and retry. Replay outbox and compare all balances with a full rebuild.
- Critical · data resurrection | Preventive mechanism: Central live filters, tombstones, hard media purge, erasure journal and restore barrier. | Evidence or recovery: Search all projections after removal, replay backup and repeat search before opening traffic.
- High · offline or fabricated telemetry | Preventive mechanism: Minimize, label freshness and coverage, reject impossible totals. Separate measured and missing. | Evidence or recovery: Reboot, missing events, clock skew, second device, permission change and modified input. Server cannot independently prove honest phone behavior.
- High · harassment, noisy automation or helper burnout | Preventive mechanism: Per-doer caps, staged progression, availability, quiet hours, opt-out and moderation. | Evidence or recovery: Simultaneous senders, two circles, repeated notification, no helper and blocked pair.
- High · travel, DST and retroactive edits | Preventive mechanism: Effective timezone periods, local-date uniqueness, elapsed-time deadlines and rebuilds. | Evidence or recovery: Spring gap, fall repeat, leap day, week transition, date-line travel and edits at exactly 24 h.
- High · bottleneck or stalled async work | Preventive mechanism: Short transactions, bounded pools, thread isolation, cursor pages, durable retries. | Evidence or recovery: Saturation test, lock contention, SIGTERM, delayed provider, dead-letter redrive and measured recovery time.
- High · silent AI drift | Preventive mechanism: Named owners and interfaces, small changes, CI contract snapshots, execution receipts and negative tests. | Evidence or recovery: Resume from a fresh conversation using only the next prompt and repository. Deliberately introduce fixture drift and verify refusal.
- High · Android process loss, OEM delays or ANR | Preventive mechanism: Persist intent, generation checks, fresh reads, bounded unique work and accessible foreground flows. | Evidence or recovery: Real process kill, Doze, revoked permission and battery-restricted devices. Periodic work is inexact [5].
- High · social gaming or unfair rank | Preventive mechanism: Best-three cap, separate unreviewed status, stable tie handling and explainable revisions. | Evidence or recovery: Simulate colluding easy challenges and long workdays. Quantify limits. No claim of fraud-proof scoring.
- High · deployment mismatch | Preventive mechanism: Expand first, compatible binaries, traffic gates and verified restore. | Evidence or recovery: Old client against new API, previous image against expanded schema and interrupted backfill.

### Conditions that remain open

- **P1** requires a documented policy and data-protection determination for the specific audience, distribution channel, recipient, data fields and intervention path. A provider statement about parental control or an administrator API is insufficient for friends and couples. No permission request or development shortcut can substitute for this evidence.
- **P2** requires proof that the target phones actually permit temporary cross-app enforcement with immediate end-user exit, crash recovery, expiry, offline safety and no lockout of essential apps. Test on the intended consumer device class. A managed-device demonstration alone is insufficient.
- **P3** requires actual operator inputs including application ID ownership, regions, working credentials, moderation staff, email domain, privacy and retention approval, deletion web URL, signed release channel and SLO ownership. Use fakes offline until the affected gate.
- **Decisions** in the register require dated approval of the exact wording before the first dependent change. A changed value requires a new revision, impact review and rerun of affected tests. Completion of a prompt never implies product approval.

---

## PART 5 - DEVELOPMENT ROADMAP (S01-S77 + O1-O5)

The count follows the work boundaries. A separate prompt is justified when an independently testable contract, privilege boundary, asynchronous worker, platform capability, data migration or user journey changes. Existing functionality is exercised at checkpoints before the next group depends on it. Small closely related changes share one prompt. In particular, uploads, validation, attaching a submission, consuming evidence and resolving a result each have distinct failure and rollback behavior.

The main sequence has **77 required steps**. Five optional prompts sit after S62. Selecting all five gives 82 prompts. With the current selections, skip all five. The sequence is linear for execution. Direct inputs below show the technical dependencies, including cross-cutting checkpoints. Read the first-use decisions in Part 1 before approving them.

### Foundation and trust boundaries

- S01 | Deliverable: Establish a reproducible repository | Direct inputs: none | Decision or gate: —
- S02 | Deliverable: Build the Android shell and lifecycle test harness | Direct inputs: S01 | Decision or gate: —
- S03 | Deliverable: Define the FastAPI boundary and wire format | Direct inputs: S01 | Decision or gate: —
- S04 | Deliverable: Install PostgreSQL and a safe migration pipeline | Direct inputs: S03 | Decision or gate: —
- S05 | Deliverable: Enforce actor isolation, audit and mutation identity | Direct inputs: S03, S04 | Decision or gate: —
- S06 | Deliverable: Make scheduled work and events durable | Direct inputs: S04, S05 | Decision or gate: —
- S07 | Deliverable: Distribute rate limits and protect safety operations | Direct inputs: S03, S05, S06 | Decision or gate: —
- S08 | Deliverable: Connect Android transport and private storage | Direct inputs: S02, S03, S05, S07 | Decision or gate: —
- S09 | Deliverable: Checkpoint · device, API, database and workers | Direct inputs: S02, S03, S04, S05, S06, S07, S08 | Decision or gate: —

### Identity, safety and circles

- S10 | Deliverable: Register and verify an email identity | Direct inputs: S05, S06, S07, S09 | Decision or gate: D01, D21
- S11 | Deliverable: Issue, rotate and revoke sessions | Direct inputs: S05, S07, S10 | Decision or gate: —
- S12 | Deliverable: Recover passwords without exposing accounts | Direct inputs: S10, S11 | Decision or gate: —
- S13 | Deliverable: Complete Android sign-in and recovery | Direct inputs: S08, S10, S11, S12 | Decision or gate: —
- S14 | Deliverable: Checkpoint · authentication and revocation | Direct inputs: S10, S11, S12, S13 | Decision or gate: —
- S15 | Deliverable: Define civil time, profile and daily boundaries | Direct inputs: S06, S11, S14 | Decision or gate: D03
- S16 | Deliverable: Isolate workforce administration | Direct inputs: S05, S11, S14 | Decision or gate: —
- S17 | Deliverable: Enforce contact safety and moderation | Direct inputs: S06, S11, S16 | Decision or gate: D06
- S18 | Deliverable: Create circles and pending requests | Direct inputs: S05, S07, S15, S17 | Decision or gate: D02
- S19 | Deliverable: Serialize admission, transfer and exit | Direct inputs: S06, S17, S18 | Decision or gate: —
- S20 | Deliverable: Complete circle management on Android | Direct inputs: S13, S17, S18, S19 | Decision or gate: —
- S21 | Deliverable: Checkpoint · role isolation and capacity | Direct inputs: S14, S16, S17, S18, S19, S20 | Decision or gate: —

### Delivery, communication and personal growth

- S22 | Deliverable: Create an authorized inbox and delivery preferences | Direct inputs: S06, S15, S17, S19, S21 | Decision or gate: D05
- S23 | Deliverable: Deliver and reconcile Android push | Direct inputs: S08, S11, S22 | Decision or gate: —
- S24 | Deliverable: Authorize live events and REST recovery | Direct inputs: S06, S07, S11, S19, S22 | Decision or gate: —
- S25 | Deliverable: Implement circle chat and reactions | Direct inputs: S17, S19, S22, S24 | Decision or gate: D07
- S26 | Deliverable: Checkpoint · chat, push and reconnect | Direct inputs: S21, S22, S23, S24, S25 | Decision or gate: —
- S27 | Deliverable: Model private goals and dated instances | Direct inputs: S05, S15, S21 | Decision or gate: D04
- S28 | Deliverable: Commit and correct activity logs atomically | Direct inputs: S06, S15, S27 | Decision or gate: —
- S29 | Deliverable: Build Today, checklist and offline reconciliation | Direct inputs: S08, S13, S15, S27, S28 | Decision or gate: —
- S30 | Deliverable: Reconcile streaks and kept-day history | Direct inputs: S06, S15, S27, S28, S29 | Decision or gate: —
- S31 | Deliverable: Checkpoint · local days and offline writes | Direct inputs: S15, S26, S27, S28, S29, S30 | Decision or gate: —

### Consent, digital wellbeing and recovery

- S32 | Deliverable: Create versioned accountability contracts | Direct inputs: S17, S19, S22, S24, S31 | Decision or gate: D08
- S33 | Deliverable: Build the doer and helper consent controls | Direct inputs: S13, S20, S32 | Decision or gate: —
- S34 | Deliverable: Assign available accountability partners | Direct inputs: S06, S15, S19, S22, S32, S33 | Decision or gate: D09
- S35 | Deliverable: Measure private Android usage safely | Direct inputs: S02, S08, S15, S33 | Decision or gate: D10
- S36 | Deliverable: Validate usage summaries and scoped projections in isolation | Direct inputs: S05, S15, S32, S35 | Decision or gate: —
- S37 | Deliverable: Send bounded nudges and reminders | Direct inputs: S07, S22, S32, S34 | Decision or gate: D12
- S38 | Deliverable: Run the four-stage intervention state machine | Direct inputs: S15, S34, S35, S36, S37 | Decision or gate: D11
- S39 | Deliverable: Authorize one bounded timeout per app | Direct inputs: S32, S37, S38 | Decision or gate: —
- S40 | Deliverable: Bound and revalidate queued timeouts | Direct inputs: S06, S32, S38, S39 | Decision or gate: —
- S41 | Deliverable: Connect the support journey on Android | Direct inputs: S23, S33, S34, S36, S37, S38, S39, S40 | Decision or gate: —
- S42 | Deliverable: Offer voluntary breathing and focus recovery | Direct inputs: S30, S35, S38, S41 | Decision or gate: D13
- S43 | Deliverable: Checkpoint · revocation and accountable support | Direct inputs: S26, S31, S32, S33, S34, S35, S36, S37, S38, S39, S40, S41, S42 | Decision or gate: —

### Challenges, evidence and adjudication

- S44 | Deliverable: Define challenges and participation transitions | Direct inputs: S17, S19, S22, S28, S43 | Decision or gate: D14, D16
- S45 | Deliverable: Build challenge creation and participation UI | Direct inputs: S20, S29, S44 | Decision or gate: —
- S46 | Deliverable: Authorize private proof uploads | Direct inputs: S05, S07, S44 | Decision or gate: D15
- S47 | Deliverable: Inspect and sanitize media in isolation | Direct inputs: S06, S46 | Decision or gate: —
- S48 | Deliverable: Attach validated proof and start the review clock | Direct inputs: S44, S46, S47 | Decision or gate: —
- S49 | Deliverable: Enforce one-time viewing and hard deletion | Direct inputs: S06, S19, S32, S47, S48 | Decision or gate: —
- S50 | Deliverable: Connect capture, upload and transient review on Android | Direct inputs: S08, S45, S46, S47, S48, S49 | Decision or gate: —
- S51 | Deliverable: Settle human reviews and unanswered timeouts | Direct inputs: S06, S22, S44, S48, S49, S50 | Decision or gate: —
- S52 | Deliverable: Evaluate log-based challenges independently | Direct inputs: S28, S30, S44, S51 | Decision or gate: —
- S53 | Deliverable: Resolve disputes without retaining evidence | Direct inputs: S16, S17, S44, S49, S51, S52 | Decision or gate: D17
- S54 | Deliverable: Separate section cleanup from appeal history | Direct inputs: S22, S45, S51, S52, S53 | Decision or gate: —
- S55 | Deliverable: Checkpoint · evidence through dispute | Direct inputs: S43, S44, S45, S46, S47, S48, S49, S50, S51, S52, S53, S54 | Decision or gate: —

### Weekly competition and shared routines

- S56 | Deliverable: Project the best three wins and lifetime progression | Direct inputs: S06, S28, S51, S52, S53, S55 | Decision or gate: D18, D19
- S57 | Deliverable: Calculate usage bonuses and daily totals | Direct inputs: S15, S36, S56 | Decision or gate: —
- S58 | Deliverable: Reset weekly standings without losing corrections | Direct inputs: S15, S30, S53, S56, S57 | Decision or gate: —
- S59 | Deliverable: Compete in consenting pairs and teams | Direct inputs: S19, S22, S58 | Decision or gate: —
- S60 | Deliverable: Present rankings, badges and scoring explanations | Direct inputs: S20, S45, S56, S57, S58, S59 | Decision or gate: —
- S61 | Deliverable: Checkpoint · competition correctness under retries | Direct inputs: S31, S43, S55, S56, S57, S58, S59, S60 | Decision or gate: —
- S62 | Deliverable: Synchronize shared rituals | Direct inputs: S15, S19, S22, S24, S31, S61 | Decision or gate: D20

### Optional relationship features

- O1 | Deliverable: Acknowledge a helper privately | Direct inputs: S22, S37, S62 | Decision or gate: C1
- O2 | Deliverable: Attach a short friend voice note | Direct inputs: S32, S39, S41, S47, S49, S62 | Decision or gate: C2
- O3 | Deliverable: Present a kind comeback after a lapse | Direct inputs: S30, S42, S62 | Decision or gate: C3
- O4 | Deliverable: Generate a private round-end recap | Direct inputs: S30, S37, S58, S62 | Decision or gate: C4
- O5 | Deliverable: Unlock a real-life plan with a helper | Direct inputs: S22, S30, S32, S62 | Decision or gate: C5

### Erasure, operations and release engineering

- S63 | Deliverable: Enforce retention across every store | Direct inputs: S06, S17, S25, S30, S36, S49, S53, S58, S62 | Decision or gate: D21
- S64 | Deliverable: Delete accounts with a recoverable cascade | Direct inputs: S11, S19, S32, S44, S49, S53, S59, S63 | Decision or gate: —
- S65 | Deliverable: Deliver deletion in the app and on the web | Direct inputs: S13, S19, S20, S64 | Decision or gate: —
- S66 | Deliverable: Checkpoint · erasure and revocation across domains | Direct inputs: S43, S55, S61, S62, S63, S64, S65 | Decision or gate: —
- S67 | Deliverable: Define secure environments and immutable delivery | Direct inputs: S04, S06, S07, S16, S46, S66 | Decision or gate: D22
- S68 | Deliverable: Instrument operations and exercise alerts | Direct inputs: S03, S06, S23, S24, S49, S64, S67 | Decision or gate: —
- S69 | Deliverable: Build signed Android and compatible backend release candidates | Direct inputs: S02, S09, S55, S61, S67, S68 | Decision or gate: —
- S70 | Deliverable: Checkpoint · live staging integrations | Direct inputs: S16, S23, S24, S47, S49, S65, S67, S68, S69 | Decision or gate: P3 staging
- S71 | Deliverable: Prove performance, migration safety and disaster recovery | Direct inputs: S04, S06, S63, S66, S67, S68, S69, S70 | Decision or gate: —

### Mandatory capability gates and final verification

- S72 | Deliverable: Gate · establish permissible peer monitoring | Direct inputs: S32, S35, S36, S43, S57, S70, S71 | Decision or gate: P1 review
- S73 | Deliverable: Connect approved activity and accountability paths | Direct inputs: S35, S36, S37, S38, S41, S57, S72 | Decision or gate: P1
- S74 | Deliverable: Gate · verify real Android enforcement authority | Direct inputs: S39, S40, S41, S72, S73 | Decision or gate: P2 review
- S75 | Deliverable: Integrate approved bounded app control | Direct inputs: S39, S40, S41, S43, S73, S74 | Decision or gate: P1, P2
- S76 | Deliverable: Checkpoint · full integrated release candidate | Direct inputs: S55, S61, S62, S66, S70, S71, S73, S75 | Decision or gate: P1, P2, P3
- S77 | Deliverable: Decide production readiness without publishing | Direct inputs: S66, S69, S70, S71, S72, S73, S74, S75, S76 | Decision or gate: P1, P2, P3

---

## PART 6 - IMPLEMENTATION PROMPT LIBRARY (SEE FILE 02)

The original HTML had an interactive 'prompt finder' with 82 copy-paste coding prompts (S01-S77 and O1-O5). Each prompt had 15 labelled sections: A Objective, B Existing context, C Prerequisites, D Scope, E Implementation, F Android, G Backend, H Database, I API contracts, J Security, K Edge cases, L Testing, M Acceptance, N Completion report, O Handoff.

Those prompts are written to make a coding agent BUILD one step per session. In THIS session you must not execute them. FILE 02 contains their step-specific content (scope, database, API, security, edge cases, tests, acceptance) with repeated boilerplate removed, so you can decide what the repository SHOULD contain after each step and compare it with what it DOES contain.

Original generic rules every prompt carried (apply them when you document, not as build orders): inspect before editing; never rely on chat history; preserve Kotlin/Compose + FastAPI/Python + PostgreSQL/Alembic + REST; stop and report on conflicts or architecture changes; require stored owner approval for D/C rules; mark only verified work PASS; update IMPLEMENTATION_STATUS.md, CHANGELOG.md and the six other root docs from verified code; one step per session; do not start the next step.

---

## PART 7 - INTEGRATION AND REGRESSION PLAN

### Evidence standard

This specification defines tests for a future application. No app build, test, migration, deployment or policy approval has occurred. A test that could not run is **BLOCKED**, never PASS. A future external check belongs to a named later gate only if the current feature remains safely isolated. An unavailable required test cannot be moved out of a step to mark it complete.

Maintain a verification runner from Step 01. Add each command the first time its technology is installed. A CI pass must identify the tested source tree, build digest, lockfile fingerprint, migration head, device or emulator/API, selected options, rules revision, fixture seed, timestamp, command, counts, failures and redacted artifact paths. Use a clean job without hidden local state. No placeholder command, blanket skip, empty test collection or snapshot regeneration counts as evidence.

- Each change | Execute from the appropriate module: Inspect diff and status. Run scripts/verify with relevant suites and dependency regressions. Re-run failure cases after fixes. | Stop when: Unexpected file, undocumented public change, missing approver or dirty generated artifact.
- Android | Execute from the appropriate module: Gradle wrapper lint, testDebugUnitTest, assembleDebug and connectedDebugAndroidTest for lifecycle or UI. Test release assembly and minification once available. | Stop when: Compilation, lint gate, device tests, saved-state restoration or main-thread checks fail.
- API and jobs | Execute from the appropriate module: Locked uv environment, Ruff, mypy, pytest unit/integration/security, real PostgreSQL and Redis, contract examples, worker crash and concurrent transaction cases. | Stop when: Wrong status, sensitive data exposure, unexpected database writes or racing effects.
- Schema | Execute from the appropriate module: Alembic heads, history, upgrade head on blank and last populated snapshot, reviewed downgrade on disposable DB where safe, re-upgrade, check, RLS and grants diff. | Stop when: More than one unexplained head, drift, blocked DDL, unreviewed data loss or rollback incompatibility.
- Major boundary | Execute from the appropriate module: All preceding checkpoints, current integration and representative end-to-end tests with both allowed and denied actors. | Stop when: Any required dependency is simulated without an explicitly assigned later live gate.
- Release candidate | Execute from the appropriate module: Clean locked build, all regressions, security verification, physical devices, providers, load, restore, rollout rehearsal and policy review. | Stop when: Any changed image, signing identity, approval, schema or scope lacks refreshed evidence.

### Checkpoint scenarios

- 09 | Setup and action: Real emulator, two ASGI instances, one DB, two workers. Drop response after commit and retry with same key. | Observable result: One row, one durable effect, interoperable envelope, no RLS carryover.
- 14 | Setup and action: Two devices rotate, replay, reset and sign out. Try expired, wrong-audience and invalid-session tokens. | Observable result: One successor, reuse invalidation, no credential leak or protected back-stack access.
- 21 | Setup and action: Leader has one slot. Approve two pending requests simultaneously. Remove a member. | Observable result: One admission, other conflict. No visibility through an old request or new pooled connection.
- 26 | Setup and action: Kill worker after send, drop Pub/Sub, deny notifications and reconnect a former member. | Observable result: Live members converge by REST. Others cannot read message or tombstone payloads.
- 31 | Setup and action: Add a log offline, cross midnight, edit at 24 h, travel and replay schedule. | Observable result: Date correction is explicit. History, feed, checklist and streak agree.
- 43 | Setup and action: Five helpers, two circles and test-only usage. Revoke mid-queue and dismiss locally. | Observable result: Caps, denial and override survive retries. No real peer data leaves the isolated build.
- 55 | Setup and action: Validated proof enters review at 10:05 UTC, section sweep runs at 12:00 UTC, review deadline at 22:05 UTC. | Observable result: Sweep preserves the review. A 22:05 vote loses to unanswered timeout under the proposed boundary. Only one result and no archived proof.
- 61 | Setup and action: Apply the signed-off formula to wins, late appeals, missing usage, pair ties and duplicate jobs. | Observable result: Ledger, weekly ranking and an independently written oracle agree across revisions.
- 66 | Setup and action: Delete a multi-role user after transfer with a pending proof upload and old token. | Observable result: Current access ends, affected projections update, receipt waits for purge and the exact tombstone appears.
- 70–71 | Setup and action: Real staging providers, isolated signed candidate, multi-device delivery, load, PITR, rollback. | Observable result: Recorded provider outcomes, measured objectives, restored erasure barrier and working previous image.
- 72–75 | Setup and action: Check current distribution rules, evidence, actual device authority and supervised failure tests. | Observable result: Both gates pass with genuine evidence or launch stays blocked. One capability cannot clear the other.
- 76–77 | Setup and action: Rebuild from locked inputs. Run integrated journeys again on the final candidate. | Observable result: One release manifest ties every required test and approval to the exact revision.

### Scoring reference fixtures

**Confirmed** — 10 verified, 5 unreviewed, up to three counted wins per day, up to 30 usage points, missing data never treated as measured zero. **Proposed D18** — best three per circle, a linear six-hour usage curve and no deduction. **Proposed D19** — XP and roster rules. The worked values below apply only if those defaults are approved.

- A | Scored passes: Two verified and one unreviewed | Observed usage: 180 min | Challenge + bonus: 25 + 15 | Expected: 40
- A revised | Scored passes: A fourth verified displaces the unreviewed result | Observed usage: 180 min | Challenge + bonus: 30 + 15 | Expected: 45
- A reversed | Scored passes: Fourth win overturned | Observed usage: 180 min | Challenge + bonus: 25 + 15 | Expected: 40
- B | Scored passes: One unreviewed | Observed usage: Permission missing | Challenge + bonus: 5 + unavailable | Expected: 5, no measured usage value
- C | Scored passes: Three verified | Observed usage: Confirmed complete 0 min | Challenge + bonus: 30 + 30 | Expected: 60
- D | Scored passes: Four verified | Observed usage: 361 min | Challenge + bonus: 30 + 0 | Expected: 30
- E | Scored passes: No wins | Observed usage: Partial report of 0 min | Challenge + bonus: 0 + unavailable | Expected: 0, no perfect-use bonus

For a fresh weekly period, start at zero and keep previous revisions. Test Sunday qualification, Monday resolution, late correction, changed roster, tie and departure. Generate independent random event sequences. Compare current values after every event, after replay and after full recomputation. Do not reuse production scoring functions in the oracle.

### Release test population

Use synthetic identities for owner, transferee, pending applicant, removed member, blocked pair, doer, available and unavailable helper, participant, reviewer, outsider, two assigned and unassigned administrators, expired JWT and least-privileged worker. Include two circles sharing members. For each route check path, query, body, parent-child mismatch, stale version, unauthorized replay, disabled option, websocket, notification, cache, worker and direct SQL as applicable.

Test API 29, 30, 31, 33, 34, 35, 36 and 37 where supported, plus the latest mandatory submission target at execution. Include a low-memory emulator, a reference Android device and at least two OEM families, such as Samsung and Xiaomi. Distinguish process death from activity recreation and force-stop from ordinary backgrounding. Verify dark mode, display cutouts, large text, TalkBack, slow network, metered and offline operation, Doze, battery saver, overlay absence, withdrawal and OS updates. Missing physical evidence blocks the relevant device gate.

### Failure protocol and owner approvals

When a required test fails, preserve symptoms and a minimal reproducer, identify the last passing revision, fix only the relevant layer, add a regression, rerun affected and preceding checks and refresh evidence. A schema or architectural change pauses for an impact note, migration and rollback plan, affected consumers and explicit owner decision. Never delete tests to achieve green status.

The owner can approve a proposed rule in the coding conversation by identifying its exact ID and quoted revision. The coding agent must store that message reference and the exact accepted text in docs/decisions/. A batch approval can include a listed set of unchanged rules. Silence and pasting an implementation prompt never count as approval. New values invalidate affected examples and downstream evidence. Unselected O1–O5 can be skipped without a product change.

---

## PART 8 - PRODUCTION READINESS CHECKLIST

**Initial verdict — NO-GO.** Each row requires an evidence path, revision, accountable reviewer and date. Unchecked means unverified. A successful build cannot override a failed platform, privacy, security or operational requirement.

### Product and distribution

- Every supplied requirement has a disposition, a step, a test and a release status. Required capabilities are demonstrated. Candidate scope matches written selections.
- All affected D rules have exact approval. No unapproved payment, automatic sharing, role privilege or expanded channel appeared in the build.
- P1 covers real monitoring, activity, ranking, recipients and interventions. The actual channel and jurisdiction permit the complete implementation [1,20].
- P2 demonstrates real supported cross-app restrictions, end-user release, offline safety and emergency exclusions on target phones [2,21]. No accessibility abuse, evasion or coercion.
- P3 identifies owner, app ID, operating regions, permission declarations, current target API, store listing, signed build, support contacts, staffed moderation, budget and incident rota.
- Privacy policy, Data safety declarations, third-party SDK disclosures, prominent consent, retention, deletion in-app and public web path agree with observed behavior [19,20].
- User content terms, reporting, blocking, enforcement and social application child-safety obligations have operational owners and current evidence [22,23]. Verify audience and age requirements with qualified reviewers before launch.

### Security and data integrity

- Threat model reviewed against OWASP MASVS and API risks [24,25]. Independent security review completed. No open critical or high-impact defect, credential leak, unauthorized access, score or quota bypass.
- JWT verification, password storage, rotation and reuse tests, MFA, IP controls, audit immutability, least privilege, signed media isolation, secret rotation and TLS verified.
- Per-endpoint RBAC/ABAC, RLS, direct database constraints, connection reuse and revocation tests pass. Backups and deletion journal cannot reintroduce removed data.
- Soft deletes vanish everywhere. Hard media deletion has provider evidence, orphan and late-upload coverage, no recoverable cached copies under application control and no proof access through disputes.
- Concurrency checks cover final slot, log retries, simultaneous helpers, view redemption, verdict race, score displacement, history correction, ledger recomputation and roster locking.

### Android and service quality

- Verified accessibility, restoration, memory, battery, network, timezones, notifications, real-device permissions and work constraints. No known ANR, crash loop or lost critical operation in release scenarios.
- Clean minified signed AAB and exact API image tested together. Upload and signing keys separated [26]. No debug authorities, permissive trust anchors, exposed credentials or test services.
- API compatibility, prior client, paging, duplicates, idempotency, worker leases, retries, dead letters and degraded mode tested. No required handler, stale job or missing operational owner.
- Load, query plans, pool and lock budgets, latency, backlog, physical delivery and recovery objectives have measured results against approved targets.
- Android crash and backend alerts reach the authorized receiver. Runbooks cover abuse, key compromise, stuck restriction, broken purge, incorrect awards, outage and rollback.

### Deployment decision

- Restore rehearsal meets agreed recovery point and recovery time. Reapply erasures, retire old sessions, stop stale notifications and compare balances before reopening.
- One migration runner, verified expansion and rollback compatibility, staged health thresholds, known-good API digest and client forward-fix plan documented. Proposed rollout 1% → 10% → 50% → 100% only with operator approval and stable evidence at each stage.
- Stop rollout immediately for privacy leak, trapped device, unauthorized grant, cap breach, incorrect credit, proof retention or sustained SLO breach. Disable affected server path, release controls safely, protect evidence, restore compatible service and notify authorized responders.
- Final evidence names the revision, owner approvals, unresolved risks and explicit GO/NO-GO. Human deployment approval is a separate action.

### Primary technical references

These references support technical limits and controls. Product rules come from the supplied material and owner decisions. Recheck policies and SDK requirements against the actual release date. The linked pages do not constitute approval for this product.

1. Google Play monitoring and stalkerware restrictions (https://support.google.com/googleplay/android-developer/answer/9888380)
2. Android DevicePolicyManager and setPackagesSuspended (https://developer.android.com/reference/android/app/admin/DevicePolicyManager)
3. Android UsageStatsManager permissions and event queries (https://developer.android.com/reference/android/app/usage/UsageStatsManager) and usage event definitions (https://developer.android.com/reference/android/app/usage/UsageEvents.Event)
4. Google Play target API requirements (https://support.google.com/googleplay/android-developer/answer/11926878) and Android 17 SDK configuration (https://developer.android.com/about/versions/17/setup-sdk)
5. WorkManager periodic work and inexact scheduling (https://developer.android.com/reference/androidx/work/PeriodicWorkRequest)
6. Foreground service background start restrictions (https://developer.android.com/develop/background-work/services/fgs/restrictions-bg-start) and notification permission (https://developer.android.com/develop/ui/views/notifications/time-sensitive)
7. Compose state lifespans (https://developer.android.com/develop/ui/compose/state-lifespans)
8. Android Keystore (https://developer.android.com/privacy-and-security/keystore)
9. Firebase Cloud Messaging delivery and resynchronization (https://firebase.google.com/docs/cloud-messaging/android/receive-messages)
10. FastAPI concurrency (https://fastapi.tiangolo.com/async/)
11. SQLAlchemy session concurrency (https://docs.sqlalchemy.org/en/20/orm/session_basics.html)
12. PostgreSQL row security (https://www.postgresql.org/docs/current/ddl-rowsecurity.html) and explicit locks (https://www.postgresql.org/docs/current/explicit-locking.html)
13. RFC 8725, JWT best current practices (https://www.rfc-editor.org/rfc/rfc8725.html)
14. RFC 9700, replay and refresh-token protection (https://www.rfc-editor.org/rfc/rfc9700.html)
15. OWASP password storage guidance (https://cheatsheetseries.owasp.org/cheatsheets/Password_Storage_Cheat_Sheet.html)
16. Alembic autogeneration and its limits (https://alembic.sqlalchemy.org/en/latest/autogenerate.html)
17. AWS presigned request reuse (https://docs.aws.amazon.com/prescriptive-guidance/latest/presigned-url-best-practices/faq.html)
18. PostgreSQL point-in-time recovery (https://www.postgresql.org/docs/current/continuous-archiving.html)
19. Google Play account deletion requirements (https://support.google.com/googleplay/android-developer/answer/13327111)
20. Google Play user data policy (https://support.google.com/googleplay/android-developer/answer/10144311)
21. Google Play AccessibilityService requirements (https://support.google.com/googleplay/android-developer/answer/10964491)
22. Google Play user-generated content (https://support.google.com/googleplay/android-developer/answer/9876937)
23. Google Play child endangerment and social app obligations (https://support.google.com/googleplay/android-developer/answer/9878809)
24. OWASP MASVS (https://mas.owasp.org/MASVS/)
25. OWASP API Security Top 10 (https://owasp.org/API-Security/editions/2023/en/0x11-t10/)
26. Android application signing (https://developer.android.com/studio/publish/app-signing)
