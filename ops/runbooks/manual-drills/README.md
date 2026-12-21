# Manual Emulator & Device Drill Runbooks (All PARTIAL Steps)

> Owner-run procedures derived from `02_STEP_DIGESTS.md` and `quality/evidence/S*.txt`.
> The assistant does **not** run emulators or claim these passed. Run locally and paste output to update each step's evidence file.

## Common Preconditions
- Local backend stack running (Docker PostgreSQL 17.6 + Redis 7.4.12 + Mailpit `v1.24.1`) when step tests live REST/WSS.
- Android emulator (`Pixel_6_API_37` or current API 34–37 image) with debug APK installed:
  `.\android\gradlew.bat -p android --console=plain :app:installDebug`
- Record format for every drill: `Date | Device/API | Result (PASS/FAIL) | Notes/log excerpt` inside `quality/evidence/SXX.txt`.

| Step | Est. min | Remaining Drill | Exact Action & Expected Result | Pass / Fail Criteria |
| --- | --- | --- | --- | --- |
| **S20** | 10 | Live two-user circle flow + denied external deep link | User A creates circle, rotates invite, User B joins; attempt external deep link while signed out. | A/B see correct membership; signed-out deep link redirects to sign-in with zero circle data leak. *(TalkBack deferred to GUI phase.)* |
| **S21** | 10 | Role UI journey | Switch leader/member/non-member across circle management screens. | Non-member gets 404/denied; leader-only controls hidden/rejected for members. *(Backend matrix already PASS.)* |
| **S24** | 10 | WSS lifecycle, reconnect, gap recovery, dedup | Background app 60 s, kill network, trigger 3 server events, reconnect. | Single contiguous sync catch-up via `GET /v1/sync`, zero duplicate rows, clean reconnect. |
| **S25** | 15 | Two-device chat reconnect with pending draft across process restart | Type draft on Device A, kill app PID while offline, restore network & relaunch. | Draft restored cleanly; sent message deduplicated; Device B sees message with no read receipt. |
| **S26** | 10 | Delivery checkpoint with fake push + real REST/WSS | Trigger message + inbox notification with fake push payload; tap notification. | Generic lock-screen text; tap opens authorized destination; live FCM stays at `S70`. |
| **S29** | 10 | Today offline restart, reconnect, duplicate tap, stale update | Airplane mode → log 2 items → force-stop → relaunch → reconnect → rapid double-tap save. | Exactly 1 row per idempotency key; stale revision prompts clean refresh. |
| **S31** | 10 | Growth process interruption across local date boundary | Set emulator clock to `23:58`, queue offline log, advance past `00:02`, reconnect. | Log attaches to original local date; streak reflects closed boundary cleanly. |
| **S33** | 10 | Consent scope preview + revocation retry after process death | Offer contract, review scope preview, toggle revoke offline, kill PID, reconnect. | Preview matches exact scopes; revocation retries and completes after restart. |
| **S34** | 5 | Partner rotation UI drill | Toggle helper availability, trigger boundary rotation, view assigned partner. | Assignment matches `D09` (max 2 doers/helper/day) with zero implicit permission. |
| **S35** | 15 | Usage grant/revoke, no-egress, responsiveness, restart | Grant usage access → inspect local screen → verify zero network egress in proxy/log → revoke OS access → restart app. | Local `UsageDatabase` purged immediately on revoke; zero usage egress; no main-thread jank. |
| **S39** | 5 | Android release/override check (backend PASS) | Trigger timeout lease in debug/test harness; verify prominent local exit / manual override ends lease immediately. | Release/override succeeds offline; real OS enforcement remains gated on `P2`. |
| **S41** | 10 | Support journey manual spot-check | Send nudge/alert within `D12` cap; attempt over-cap send. | Within-cap succeeds; over-cap displays bounded rejection (`429`). *(Automated `SupportJourneyTest` 1/1 already PASS.)* |
| **S42** | 10 | Recovery process restoration + screen-reader label check | Start 20-min focus timer, kill PID, relaunch; dismiss prompt. | State recovers safely; no medical claims; max 1 auto-prompt/day. *(Full TalkBack walkthrough deferred to GUI phase.)* |
| **S43** | 15 | Revocation + accountable support checkpoint | Revoke active grant mid-stage; confirm queued nudge/timeout suppressed. | Zero stale hints or post-revocation side effects across restart. |
| **S45** | 10 | Challenge creation/participation manual spot-check | Create binary-log & proof challenges; decline invite. | Decline is terminal; immutable after invite. *(Automated `ChallengesJourneyTest` 1/1 already PASS.)* |
| **S50** | 15 | Capture, conditional upload, one-time view, purge | Upload synthetic JPEG, redeem stream once, attempt second open. | Second open denied immediately; sanitized object purged. *(Automated `ProofJourneyTest` 1/1 already PASS.)* |
| **S54** | 5 | Cleanup vs appeal history spot-check | Archive settled undisputed challenge; verify active dispute stays visible. | Undisputed archived after 12h UTC; active appeal link preserved. *(Automated `DisputesJourneyTest` 2/2 already PASS.)* |
| **S55** | 15 | Evidence-through-dispute checkpoint drill | File dispute within 48h, submit written statements (≤1000 chars), inspect admin case. | Zero proof/thumbnails shown to admin; reversal grants `unreviewed_pass`. |
| **S61** | 10 | Competition checkpoint drill under retries | Reconnect during week close; verify dense ranks, 60-pt cap, `null` unknown usage. | No duplicate XP/badges on retry; unknown usage displays unavailable (never `0`). |

## Evidence Update Template
Append to `quality/evidence/SXX.txt`:
```text
YYYY-MM-DD | Owner manual drill | <Device/API> | PASS/FAIL | <observations / log summary>
```
