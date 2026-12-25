# RiseCircle Staging End-to-End Smoke Test Checklist

> **Target:** Signed `release` APK sideloaded onto **2 real Android phones** (or 1 physical phone + 1 Android emulator) talking to the deployed HTTPS staging backend (`Option B` — Railway/Render + PG17 + Redis + R2 + Resend + FCM).
> **Scope:** Working application verification only (UI polish and Play Store listing are deferred).

---

## Pre-Test Setup

- [ ] Both devices have internet access (Wi-Fi or cellular).
- [ ] Signed APK installed via `adb install -r android/app/build/outputs/apk/release/app-release.apk` (or transferred & sideloaded).
- [ ] `api`, `worker`, and `scheduler` services are all healthy/running in Railway/Render with zero crash loops in logs.
- [ ] You have **2 real Gmail accounts** you control (User A and User B).

---

## Step 1 — Registration, Real Gmail OTP, Verification & Login

| Step | Action | Success Criteria | Pass? |
| --- | --- | --- | --- |
| 1.1 | On Phone A, register with Gmail A + password + display name | App advances to OTP screen; API returns `202` | [ ] |
| 1.2 | Check Gmail A inbox (and spam folder) | Real OTP email from your verified `MAIL_FROM` arrives within 60s | [ ] |
| 1.3 | Enter OTP on Phone A | Verified; navigates cleanly to login/home | [ ] |
| 1.4 | Log in on Phone A with Gmail A | Session persists; lands on **Today** screen | [ ] |
| 1.5 | Repeat 1.1–1.4 on Phone B with Gmail B | Both users signed in with independent sessions | [ ] |
| 1.6 | Force-close and reopen Phone A | Stays signed in (token refresh works over HTTPS) | [ ] |
| 1.7 | Log out and log back in on Phone B | Old session revoked; fresh login succeeds | [ ] |

---

## Step 2 — Circle Creation, Join & Permissions

| Step | Action | Success Criteria | Pass? |
| --- | --- | --- | --- |
| 2.1 | User A creates circle `"Smoke Test Circle"` with join secret | Circle appears immediately in A's Circles list | [ ] |
| 2.2 | User B submits join request with circle ID + secret | Request appears in User A's pending requests | [ ] |
| 2.3 | User A approves User B's request | User B sees the circle and both appear in Members | [ ] |

---

## Step 3 — Live Circle Chat & Push Notifications

| Step | Action | Success Criteria | Pass? |
| --- | --- | --- | --- |
| 3.1 | Both open circle chat; A sends `"Hello B"` | B receives message live via WSS without manual refresh | [ ] |
| 3.2 | B reacts (heart) and replies `"Got it"` | Reaction count and reply sync live to A | [ ] |
| 3.3 | Background/lock Phone B; A sends `"Push check"` | B receives real FCM push notification (data-only hint triggers inbox/notification) | [ ] |
| 3.4 | Pull/refresh chat history & inbox | Messages load cleanly; inbox lists event & marks read | [ ] |

---

## Step 4 — Private Goals & Daily Logging

| Step | Action | Success Criteria | Pass? |
| --- | --- | --- | --- |
| 4.1 | User A creates a goal (`30` `minutes` daily) | Appears on A's **Today** screen (invisible to B) | [ ] |
| 4.2 | User A logs `15` minutes, then edits/adds `15` minutes | Progress updates accurately to `30/30`; survives app restart | [ ] |

---

## Step 5 — Challenge, Real Proof Upload (R2) & Review

| Step | Action | Success Criteria | Pass? |
| --- | --- | --- | --- |
| 5.1 | User A creates a manual-proof challenge inviting User B | B sees invite in Challenges and accepts | [ ] |
| 5.2 | User B selects a real photo (camera or gallery) & uploads | Upload completes directly to R2 HTTPS (`200`), worker validates (`ready`), B submits proof | [ ] |
| 5.3 | User A opens reviewer view and views proof once | One-time sanitized image renders on A's screen; screenshot protection active | [ ] |
| 5.4 | User A marks **Pass** (or **Fail**) | Attempt transitions cleanly; proof media purge scheduled in worker logs | [ ] |
| 5.5 | Open **Rankings** tab on both phones | Points / standings update accurately for the circle week | [ ] |

---

## Step 6 — Screen Time & Device-Private Last Used App

| Step | Action | Success Criteria | Pass? |
| --- | --- | --- | --- |
| 6.1 | On Phone A, open **Screen time** and grant Android Usage Access | Screen changes from denied/unknown to measured time | [ ] |
| 6.2 | Switch to another app (e.g., Chrome/Settings) for ~10s, return & refresh | **Observed today** updates; **Last used app** shows that app + timestamp; **Last phone active** updates | [ ] |
| 6.3 | Confirm on Phone B | User B **cannot** see Phone A's screen time or Last used app (strictly device-private) | [ ] |

---

## Step 7 — Read APIs Spot Check (Optional Curl / Postman)

Using User A's bearer token against `https://<your-api-host>`:
- [ ] `GET /v1/circles/{circle_id}/messages?limit=1` returns `next_cursor`; passing `?cursor=<token>` returns the older message.
- [ ] `GET /v1/inbox?limit=1` returns `event_id` and `next_cursor`.
- [ ] `GET /v1/me/availability` returns `200`.
- [ ] `GET /v1/me/hidden-apps` returns `200`.
- [ ] `GET /v1/me/intervention-rules` returns `200`.
- [ ] `GET /v1/me/episodes` returns `200`.

---

## Step 8 — Account Deletion Flow (Use Throwaway Account!)

> **Caution:** Test deletion on a disposable Gmail account (or last, after all other steps pass).

| Step | Action | Success Criteria | Pass? |
| --- | --- | --- | --- |
| 8.1 | On User B, open Profile → Delete account → view deletion impact | Impact summary loads (`GET /v1/me/deletion-impact`) | [ ] |
| 8.2 | Request deletion OTP; check Gmail B inbox | Real deletion OTP email arrives | [ ] |
| 8.3 | Confirm deletion with OTP | Receipt displayed; B immediately signed out & cannot log back in | [ ] |
| 8.4 | On Phone A, verify circle membership/chat/rankings | B removed/tombstoned cleanly; A's remaining history intact | [ ] |

---

## Sign-off

- **Build SHA / APK version:** `____________________`
- **Staging API URL:** `https://____________________`
- **Phone A (Model / Android API):** `____________________`
- **Phone B (Model / Android API):** `____________________`
- **Overall Result:** `PASS / FAIL`
- **Notes / Issues Found:** `____________________`
