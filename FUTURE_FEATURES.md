# Future Features (Not Yet Built)

> **Purpose:** Single source of truth for planned, deferred, or platform-blocked features so nothing is silently lost across milestones.
> **Rule:** Entries here are **not** approved for implementation or launch unless moved to an active sprint/decision. Existing decisions (`D01`–`D22`) and release gates (`P1`, `P2`, `P3`) remain authoritative.

Last updated: `2026-12-25`

---

## Status Legend

- **Deferred (Post-MVP):** Intentionally excluded from current working Android build.
- **Pending Owner Decision:** Needs explicit yes/no & scope approval before design or code.
- **Blocked (Policy / Platform):** Cannot ship publicly until legal, Play Store, or OS restrictions clear.
- **Unselected Optional (`O1`–`O5`):** Defined in PRD/status ledger (`C1`–`C5`), not selected yet.

---

## 1. Authentication & Identity

| Feature | Origin | Status | Dependencies / Exact Blocker | Notes |
| --- | --- | --- | --- | --- |
| **Google Sign-In** | v1 GrowCircle & owner inquiry | Deferred (Post-MVP) | Google Cloud OAuth project, Android package + SHA-1/SHA-256 signing certs, Credential Manager integration on Android, backend ID-token verification (`google-auth`), email linking & duplicate-account guard | Owner decision (`2026-12-25`): defer post-staging. Custom Email + Password + OTP ships first. |
| **Phone / SMS OTP Auth & Recovery** | v1 PRD (`FR-001`) | Deferred (Post-MVP) | SMS provider (Twilio/SNS), sender ID/DLT compliance (India), rate limiting & abuse budget | Email OTP already implemented end-to-end. |
| **Multi-Device Session Management UI** | v1 PRD / `sessions` schema | Deferred (Post-MVP) | Backend list/revoke-specific-session endpoints verified against `sessions` domain, Compose screen | `logout` and `logout-all` exist; per-device session UI parked. |

---

## 2. Digital Wellbeing, Monitoring & Enforcement

| Feature | Origin | Status | Dependencies / Exact Blocker | Notes |
| --- | --- | --- | --- | --- |
| **Remote App Locking / Timeout Enforcement (Android)** | v1 PRD (`FR-008`) & `S39`/`S40`/`S74` | Blocked (Policy / Platform) | Real native enforcement module (`SYSTEM_ALERT_WINDOW` / `AccessibilityService` or `DeviceAdmin`), multi-OEM physical test matrix, **`P2` policy & Play Store clearance** | Backend lease/queue machine exists (`S39`/`S40`), `FakeRestrictionAdapter` stays isolated from product navigation until `P2` clears. |
| **Peer Screen-Time Monitoring Dashboard** | v1 PRD (`FR-007`) & `S36`/`S72` | Blocked (Policy / Platform) | Explicit consent UX + **`P1` legal/privacy & Play policy clearance** | `S36` isolated projection backend exists; router stays unmounted on public release pending `P1`. |
| **Last Used App / Last Phone Active (Peer-Shared)** | Owner inquiry (`UsageStatsManager.lastTimeUsed`) | Blocked (Policy / Platform) | **`P1` legal/privacy & Play Store policy clearance**, explicit revocable peer consent UX | Owner decision (`2026-12-25`): **device-private** display is active/implemented locally in encrypted `UsageDatabase` (no new permission, no server upload); **peer-sharing** stays deferred/blocked here until `P1` clears. |
| **iOS App & Screen-Time Monitoring / Locking** | v1 PRD / multi-platform roadmap | Blocked (Policy / Platform) | Apple `FamilyControls` / `ManagedSettings` / `DeviceActivity` special entitlement approval; dedicated iOS codebase | Current rebuild (`Risecircle-android`) is Android-first. |
| **Late-Night Activity Indicator ("Up Late")** | v1 GrowCircle (`FeedGateway`) | Deferred (Post-MVP) | Explicit opt-in consent, `P1` peer-monitoring clearance, quiet-hours alignment (`D05`) | Must never leak raw activity without explicit revocable consent. |

---

## 3. Communication & Real-Time Social

| Feature | Origin | Status | Dependencies / Exact Blocker | Notes |
| --- | --- | --- | --- | --- |
| **In-App Voice & Video Calling** | v1 PRD (`FR-010`) | Deferred (Post-MVP) | WebRTC signaling + STUN/TURN (or LiveKit/Agora), CallKit/ConnectionService, timeout deferral hook | Significant infra/cost complexity; park until core build is deployed. |
| **Consensual Live Screen Sharing** | v1 PRD (`FR-011`) | Deferred (Post-MVP) | WebRTC MediaProjection, per-session consent & auto-accept time windows | Post-MVP per PRD. |
| **Collaborative Shared Drawing Canvas** | v1 GrowCircle (`ChatScreen`) | Deferred (Post-MVP) | Atomic delta storage (avoid JSON overwrite races), membership check on WS join, stroke tools | Fun social feature; not required for core accountability loop. |
| **Chat Media Attachments (Images/Video)** | v1 PRD | Deferred (Post-MVP) | Reuse S46/S47/S49 private storage & sanitizer pipeline with chat-specific retention | Text chat + reactions already implemented. |
| **Direct (1-on-1) Threads UI** | v1 PRD | Deferred (Post-MVP) | Verify backend thread scoping & block rules vs circle chat | Circle chat exists now. |

---

## 4. Gamification, UX Signature & Templates

| Feature | Origin | Status | Dependencies / Exact Blocker | Notes |
| --- | --- | --- | --- | --- |
| **Garden / Shared Ecosystem View** | v1 HTML prototype (`tab-garden`) | Deferred (Post-MVP) | Finalized visual assets + `UI polish.md` phase; reads from `competition` / `goals` daily scores | Visual delight feature — explicitly after first working build. |
| **Omnipresent Orbit (Dynamic Partner Header)** | v1 HTML prototype | Deferred (Post-MVP) | `UI polish.md` phase + real-time presence policy (`P1` if showing app state) | Can start with simple goal-completion progress ring. |
| **Circle Oath (Hold-to-Commit Onboarding)** | v1 HTML prototype | Deferred (Post-MVP) | `UI polish.md` phase + approved terms text | Onboarding UX enhancement. |
| **Goal Template Library & Pack Import** | v1 PRD (`FR-003`) & v1 `seed.ts` | Deferred (Post-MVP) | Template catalog tables/API + duplicate-warning UX | 5 starter packs from v1: Fitness, Digital Detox, Productivity, Mindfulness, Couples. |
| **Goal Milestones (Sub-tasks)** | v1 PRD (`FR-003`) | Deferred (Post-MVP) | Schema + CRUD + checklist UI | Core binary/numeric/timed goals exist. |
| **Video Proof Upload (30s)** | v1 PRD (`FR-004`) | Deferred (Post-MVP) | FFmpeg isolated validator tuning, storage cost cap, bandwidth testing | S47 sanitizer already includes FFmpeg; verify staging/prod size & cost limits first. |
| **IOU / Forfeit / Cash Wager Stakes** | v1 PRD (`FR-012`) | Deferred (Post-MVP) | Legal/payment compliance (Stripe Connect for cash), age gate (18+) | MVP uses points/manual proof challenges only. |
| **Global Anonymized Leaderboard** | v1 PRD (`FR-013`) | Deferred (Post-MVP) | Opt-in privacy consent, anti-gaming rules | Circle/pair/team rankings already built (`S58`–`S60`). |
| **Grace Mode Gifting & Streak Freeze Items** | v1 PRD (`FR-013`) | Deferred (Post-MVP) | Accounting rules & anti-abuse caps | Keep core streaks deterministic first (`S30`). |

---

## 5. Monetization, Admin & Compliance

| Feature | Origin | Status | Dependencies / Exact Blocker | Notes |
| --- | --- | --- | --- | --- |
| **Freemium Plan Limits & Billing (Free vs Pro)** | v1 PRD Section 1/30 | Deferred (Post-MVP) | Payment provider (Play Billing / RevenueCat / Stripe), server-side entitlement checks | Keep unlocked during initial friend/staging rollout. |
| **Coach / Observer Role** | v1 PRD Persona 5 | Deferred (Post-MVP) | New role permissions, read-only aggregated dashboard | Not needed for small trusted circles. |
| **Full Web Admin Dashboard** | v1 PRD Section 27 | Deferred (Post-MVP) | Separate OIDC/MFA identity provider, allowlist, assignment UI (`ops/compose/admin/README.md`) | Backend admin dispute routes exist (`S53`). |
| **Play Store Launch Artifacts & Listing** | v1/v2 launch | Deferred (Explicitly Excluded Now) | Play Developer account, 12 testers × 14 days (if personal post-Nov 2023), Data Safety, privacy policy URL, signed AAB, 16 KB check, `P1`/`P2`/`P3` | Current goal is a deployed working Android APK (sideloaded), not Play Store publication. |
| **UI Polish & Accessibility Audit Pass** | `UI polish.md` | Deferred (Explicitly After First Live Build) | Real-device captures, TalkBack, 200% font scale, dark/light themes, 48 dp touch targets | Tracked in [UI polish.md](UI%20polish.md). |

---

## 6. Unselected Optional PRD Steps (`O1`–`O5`)

From `IMPLEMENTATION_STATUS.md` — remain `BLOCKED_BY_OPEN_DECISION` until explicitly selected:
- **O1 (`C1`):** Acknowledge a helper privately
- **O2 (`C2`):** Attach a short friend voice note
- **O3 (`C3`):** Present a kind comeback after a lapse
- **O4 (`C4`):** Generate a private round-end recap
- **O5 (`C5`):** Unlock a real-life plan with a helper

---

## 7. Future AI & Ecosystem Integrations (PRD Phase 3–4)

- Apple Health / Google Fit auto-logging
- Duolingo / wearable (Oura, Whoop) integrations
- Focus Together (synchronized Pomodoro rooms)
- Circle Journal (shared motivational board)
- AI Accountability Coach, Habit Stacking AI, Smart Goal Wizard, Dynamic Challenge Generator
- AI Proof Verification (replace manual peer review — requires privacy & accuracy review)
- Growth Yearbook PDF export on circle disbanding
