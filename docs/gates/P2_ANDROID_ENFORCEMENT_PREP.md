# P2 Prep Packet — Real Android Enforcement Authority

- **Status:** `DRAFT — NOT APPROVED` (`RestrictionPort` remains **unbound**; `S74`–`S77` remain **BLOCKED** until physical-device proof + policy clearance)
- **Primary references to verify against current text:**
  - `DevicePolicyManager`: `https://developer.android.com/reference/android/app/admin/DevicePolicyManager`
  - Google Play Accessibility / Device Admin policies: `https://support.google.com/googleplay/android-developer/answer/10964491`

## 1. OS Capability Matrix (To Be Completed on Physical Devices — Never Emulator Alone)

| Android Version | OEM Family | Mechanism Tested | Independent Timeout Release on App Kill/Reboot? | User Override Works Offline? | Play Policy Eligible? | Status |
| --- | --- | --- | --- | --- | --- | --- |
| API 34 (Android 14) | Pixel (Stock) | TBD | TBD | TBD | TBD | `UNVERIFIED` |
| API 34 (Android 14) | Samsung (One UI) | TBD | TBD | TBD | TBD | `UNVERIFIED` |
| API 35/36 (Android 15/16) | Pixel (Stock) | TBD | TBD | TBD | TBD | `UNVERIFIED` |
| API 35/36 (Android 15/16) | Samsung / Xiaomi / OnePlus | TBD | TBD | TBD | TBD | `UNVERIFIED` |

## 2. Candidate Mechanisms & Honest Trade-offs
| Mechanism | Consumer Personal Phone Eligible? | Honest Trade-off / Risk |
| --- | --- | --- |
| Managed `DevicePolicyManager` (`setPackagesSuspended`) | **No** (requires Device Owner / Profile Owner) | Cannot legitimately claim enterprise/child management on personal adult phones. |
| Accessibility Service overlay/block | **High rejection risk** | Play policy strictly prohibits non-accessibility blocking/enforcement abuse. |
| In-app voluntary pause / focus reminder only | **Yes** | Does **not** satisfy hard cross-app enforcement if PRD requires real blocking — must be explicitly decided by owner if `P2` returns `NO-GO`. |

## 3. Mandatory Proof Required Before `S75`
- [ ] Written Play policy confirmation that the selected mechanism is permitted for personal adult devices.
- [ ] Physical-device evidence across min, intermediate, and current API levels + ≥ 2 OEM families.
- [ ] Verified fail-safe lease expiry surviving **app process kill, reboot, offline loss, and revoked permission**.
- [ ] Prominent local manual override ending any active restriction immediately without server connectivity.
- [ ] Protected-packages allowlist confirmed (dialer, emergency, settings, RiseCircle itself never restricted).
