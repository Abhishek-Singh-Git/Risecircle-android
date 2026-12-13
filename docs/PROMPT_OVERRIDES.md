# PROMPT OVERRIDES (read before every step; wins over the step prompt)

1. Dependencies: every step that adds Android dependencies must also update Gradle dependency locking and verification metadata. Done before S08 completes (closes the S02 gap).
2. Database time: after any lock wait, expiry, deadline and quota decisions use a fresh database clock, never the statement start time. Use the shared helper fixed in S07.
3. Retries: database retries use bounded jittered backoff, never fixed sleeps. Use the helper fixed in S07.
4. Safety limit: 120 per actor per safety operation per minute is a provisional engineering assumption. Read it from configuration, never hardcode it. Validate it at S67 load testing.
5. CI: .github/workflows/checks.yml is manual-only by owner choice (see AGENTS.md). For S09 evidence, a manual workflow run or documented clean-environment local run is accepted. Hosted automatic CI must exist before S67.
6. ui-draft/ is a parked mockup. It is not device evidence and not part of the Gradle build. Do not import from it unless the owner says so.
7. Audit mode is over. Normal build rules apply: one step per session, no PASS without running.
