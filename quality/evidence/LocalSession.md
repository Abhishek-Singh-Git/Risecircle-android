# First live emulator session

Run from the repository root with Docker Desktop in Linux mode, one unlocked test emulator, the existing JDK and SDK, uv 0.13.15, Git OpenSSL, ffmpeg and ffprobe.

```powershell
.\scripts\start-local.ps1
```

The default first run includes H2/H5 verification. Use `-SkipChecks` only on a subsequent launch after that verification succeeded on the same code. The runner reserves emulator reverse ports 8443 and 9443 without replacing existing mappings. The machine needs those ports free. The script starts disposable PostgreSQL, Redis and Mailpit containers, applies migrations, starts the API, upload service, worker and scheduler, and checks the two loopback certificates. There is no cloud dependency for OTP or push. Local push uses a fake provider.

Before installation, a two-account API check exercises registration, SMTP code delivery, verification, login, profile, circle creation, join approval and message readback. These checks do not exercise the Compose screens. If a check fails, preserve the first error and its context. Never share passwords, codes, tokens, private keys or raw proof.

## Try the installed app

The debug build with a local API certificate uses package `dev.risecircle.shell.local`. Keep PowerShell open. Choose a fresh test address such as `pilot3@example.com` and a unique synthetic password of at least 15 characters. Read the six-digit verification code at the local OTP inbox URL printed in the terminal. Mailpit is accessible to other processes on the computer. Use synthetic content only.

1. Register, verify, sign in and create a goal in minutes. Create a circle and note the test circle secret.
2. Sign out, create another test account and request to join. Switch back to approve. Confirm chat readback in both accounts after relaunch.
3. Invite the second user to a 30-minute goal. Check that a kilometre goal is absent and a minutes goal can be accepted.
4. Use a manual challenge with a synthetic image. Check status, submit explicitly, switch to the reviewer and confirm the single-view behavior.
5. Open a written appeal for a settled result. Verify the second party can find it without typing a reference. Check denied access from a separate account.
6. Record crashes, failed requests and incorrect permission outcomes first. Use the separate UI polish checklist only after the run.

Stop with Ctrl+C. Containers and temporary session files are removed on normal cleanup. Debug app storage can outlive the server. Sign out before stopping. A new session uses a fresh database and certificates and needs a fresh build. The APK is for this connected emulator session only.

## Verification record

2026-12-25. The local API started under TLS without database credentials and returned 401 on anonymous GET /v1/me. This isolated probe did not exercise authenticated reads. 17 selected backend tests passed across contract, worker registry, mocked notification scopes, infrastructure policy and observability. Ruff and strict mypy passed for the changed runtime modules. Kotlin PSI parsed the changed sources and build script. Docker engine access was denied in the assistant environment. The combined command, live PostgreSQL, emulator, device UI and APK remain unverified. No release build or publication.
