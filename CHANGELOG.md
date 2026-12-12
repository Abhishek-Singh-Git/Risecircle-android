# Changelog

## S02 - 13 December 2026 - PASS

Added the debug-only Kotlin/Compose shell, typed navigation, injectable runtime interfaces and lifecycle harness. Registered Android checks in the shared verifier and push/PR workflow. Pinned Espresso Core 3.7.0 for Android 17 instrumentation after six Compose failures. The rebuilt suite passed 39 tests and a separate background process-kill check. See [local evidence](quality/evidence/S02.txt). Hosted S02 results remain unverified.

Minimum API 29, compile and target 37. Tested on a Pixel 8 API 37 emulator. No backend, REST, schema, migration or deployment changes. Roll back the S02 shell, harness and workflow changes together while retaining S01 acceptance.

## S01 · 12 December 2026 · unreleased

The initial charter preceded backend work. S01 adds typed, immutable environment settings, secret-safe failure handling, pinned Python and uv tooling, a hash-locked development group and a shared local/CI verifier. Three suites cover the process environment, configuration and security denials. The Android and operational roots are reserved without service stubs.

Two clean Windows clones at `6233db2` each passed all 25 tests. Five deliberate faults were rejected. A restored clone passed again. The owner confirmed green hosted checks on main at `8f7ce96`. S01 passed. See [evidence](quality/evidence/S01.txt) and [status](IMPLEMENTATION_STATUS.md).

Compatibility is limited to the new developer interfaces. No existing project was replaced. There is no public API, schema delta, migration ID, infrastructure or live deployment. Revert the S01 commits in reverse order to recover the empty baseline. Leave unrelated files intact.
