# RiseCircle project charter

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

**Unselected individually** — O1 thanks, O2 voice, O3 comeback, O4 recap and O5 real-life plans. D01–D22 and C1–C5 are open. Before any step uses one, obtain the exact wording supplied by that step and store the explicit, dated owner decision, scope and evidence in `docs/decisions/`. No example, proposal or silence authorizes a product rule.

## Conditional gates

P1 requires written distribution clearance for the actual adult peer monitoring design. P2 requires supported, reversible enforcement demonstrated on real devices. Both remain open and block launch. Request owner feasibility review now. P3 separately requires operator credentials, deployment, budget and operator approvals. No provisioning or deployment is authorized.

## Verified starting point

The supplied GitHub repository was empty at inspection. The two input documents remain outside the new local checkout. S01 provides isolated configuration parsing, a locked test environment and a CI workflow. No product capability is implemented. See the [step ledger](IMPLEMENTATION_STATUS.md) for verification scope, evidence and handoff.

## S02 development boundary

S01 passed with owner-confirmed hosted evidence. The owner accepted S02 after the full Windows and API 37 emulator run passed. Hosted S02 CI is unverified. S03 began from the accepted S02 baseline at `48b54a5`. The diagnostic lab is for developers with synthetic input only. It adds no product rules or user journeys. API 29 is the minimum. Compile and target API 37 for Android 17. Compatibility with the minimum and intervening releases is not certified by an API 37 run.

## S03 server boundary

The service has private health checks and a public listener with no anonymous routes. No identity, user data or business action is available. The owner accepted S03 after the full Windows run passed. S04 is next. No D01-D22 or C1-C5 decision was required or stored. Release gates and elective selections are unchanged.

## S04 database foundation

S04 passed the full local verification run using disposable PostgreSQL 17. No domain data, Android storage or new product decision. S05 has not started.

## S05 internal security boundary

S05 passed the owner run including real PostgreSQL checks. No public identity, feature or user rule. No D01-D22 or C1-C5 decision used. S06 implementation is pending live verification.

## S06 durable work

S06 passed local PostgreSQL and Android verification. S07 is next. Owner direction from 13 December 2026: work locally only. Use scripts/verify locally. GitHub Actions and hosted checks are deferred by owner choice. Do not use remotes, branches, pushes or pull requests. No new product decisions or public features. The named obligations lifecycle.deletion, lifecycle.retention, projection.repair and event.delivery remain unresolved. Stage and production gates are closed.
