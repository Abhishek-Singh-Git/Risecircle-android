# RiseCircle mein kya baaki hai

25 December 2026 | Local repository audit | Public release abhi NO-GO

Ye checklist current source, owner test output aur repo ke gap register par based hai. External accounts ka live status verify nahi hua. Unchecked item ka matlab build, configuration ya evidence pending hai. Sab items naye features nahi hain.

## 1. Pehli usable build

- [x] H2 aur H5 ke 4 selected backend checks pass. 4 deselected filters ki wajah se. Purane H6B results us build tak limited hain.
- [ ] Current debug BuildConfig regenerate karo. API_CERT, PROOF_CERT aur API_ORIGIN verify karo. JVM aur device tests compile error se pehle start nahi hue.
- [ ] SDK tools ka XML mismatch warning resolve karo. Ye current fatal error nahi hai.
- [ ] Docker Desktop Linux, ek unlocked emulator, JDK 17, Android SDK, uv 0.13.15, OpenSSL, ffmpeg aur ffprobe ready rakho.
- [ ] Repo root se .\scripts\start-local.ps1 chalao. Isme focused H2/H5 tests, local services, synthetic API journey aur debug install hain. Pehle run mein checks skip mat karo.
- [ ] API 8443 aur proof 9443 par separate TLS verify karo. WebSocket reconnect aur access revocation test karo. ADB reverse sirf test emulator ke liye hai.
- [ ] Terminal ke Mailpit URL se test OTP dekho. Fresh synthetic account se phone UI par login karo. Script ka two-account API check Android UI ka evidence nahi hai.
- [ ] App ID dev.risecircle.shell.local aur latest APK verify karo. Session stop hone par backend data aur certificates chale jaate hain. Pehle sign out karo. Purane APK ya credentials ko reuse mat samjho.

## 2. Architecture ka mental model

Android Compose screen input leti hai. ViewModel screen state aur pending actions rakhta hai. Repository session ke saath Retrofit/OkHttp se HTTPS request bhejti hai. FastAPI user, permission aur input check karta hai. SQLAlchemy aur psycopg PostgreSQL transaction chalate hain. Alembic database structure ko version karta hai. Commit ke baad response se UI update hoti hai. Android ke paas database ka password nahi hona chahiye.

Example mein A ne B ko 30 minutes ka challenge diya. Database mein challenge aur B ka attempt alag records hain. B ko minutes wala goal choose karna hai. Server ownership aur unit dobara verify karta hai. A ko B ka private goal ID nahi milta. Event ke liye durable job record banta hai. Scheduler due job ready karta hai. Worker side effects chalata hai. WebSocket ya FCM app ko update ka hint dete hain. App authorized API se fresh data leti hai.

Photo/video ke liye app temporary upload permission leti hai. Private quarantine mein PUT ke baad confirm, validation aur sanitized asset banta hai. User explicitly submit karta hai tab review clock start hoti hai. Database metadata, ownership aur status rakhta hai. Actual bytes storage mein rehti hain.

## 3. Feature work and verification

| Area | Build ya integration baaki | Kaise verify karein |
| --- | --- | --- |
| Login, profile | Approved terms, consent text, killed-process logout recovery | OTP resend, wrong code, reset, refresh race, revoke all, account switch |
| Circles | Large rosters aur invitations ke liye paging audit | Join, approve, refuse, remove, leave, transfer, disband, block |
| Chat and sync | Older history cursor, durable retry and rejoin behavior | 50+ messages, duplicate sends, offline reconnect, access loss |
| Inbox and push | Event ID ko exact inbox row se match karna, next-page cursor, real Firebase binding | Permission denied, quiet hours, expired hints, read dismiss, sign-out |
| Goals and Today | Feed paging, own availability GET and prefill | Midnight, timezone, duplicate log, queue replay, pending discard |
| Partner support | Consent revocation and recovery across accounts | Offline withdrawal, stale permissions, repeated nudge, blocked users |
| Focus and wellbeing | Budget and hidden-app GET, authorized episode discovery and automatic recovery | Missing usage permission, reboot, partial data, multi-day results |
| Challenges | H2 UI unit filter, H5 automatic appeal discovery and H6 proof flow need combined verification | Wrong unit, private goal isolation, wrong case, failed upload, explicit submit |
| Proof and appeals | Production validator, one-view interruption, deadlines, private admin review | Corrupt media, replay, denied read, conflicting decisions, written statements |
| Scores and rituals | Verify scheduled computation, corrections, roster changes and history | Week rollover, ties, unknown data, withdrawals, duplicate check-ins |
| Deletion and safety | Protected receipt recovery decision, retention and provider cleanup | Process death, export/deletion, revoked session, backup restore and erasure replay |
| UI | After live test only, see [UI polish](<UI polish.md>) | Real captures, TalkBack, 200% text, dark theme, keyboard and navigation |

## 4. Background processing audit

The following registered effect functions contain only return None. Check whether another path already performs the work before connecting each handler. Confirm the actual scheduler and worker update the expected records and produce a receipt only after success. Repeat after a worker restart to rule out duplicates.

- [ ] challenges.review.due — review timeout
- [ ] challenges.logs.evaluate — eligible logs and challenge result
- [ ] challenges.list.cleanup — archive and cleanup
- [ ] disputes.case.escalate — overdue appeal escalation
- [ ] competition.credits.rebuild — corrected credits
- [ ] competition.daily.scores — daily result
- [ ] competition.week.close — weekly finalization
- [ ] media.orphans.sweep — abandoned uploads
- [ ] media.purge.sweep — expired proof disposal

The registry missing() reports 50 names. 46 are deletion and retention pairs for 23 domains. The other four are lifecycle.deletion, lifecycle.retention, projection.repair and event.delivery. Map these to the existing erasure, repair and retention routines, test automatic triggering, and resolve obsolete declarations. This is not evidence of 50 independent missing features.

## 5. Accounts and infrastructure

| Service | Local | Staging and production |
| --- | --- | --- |
| PostgreSQL | Disposable Docker instance | AWS RDS PostgreSQL 17, private network, separate roles, migrations, encrypted backups and restore drills |
| Redis | Disposable Docker instance | Separate Upstash Redis endpoints, TLS, credentials and outage tests |
| Email | Mailpit catches OTP locally | SES sender domain, DNS verification, delivery approvals, bounce and complaint handling |
| Push | Fake provider | Separate Firebase projects, app package configuration, Android token registration, backend FCM HTTP v1 identity, rotation and revocation |
| Media | Private disposable directory | Private S3, KMS, conditional uploads, approved origins, isolated validation and lifecycle cleanup |
| API and workers | Python processes on PC | ECR image, ECS Fargate API, worker, scheduler, private admin, media validator and one-off migrator |
| Network | ADB reverse and local TLS | Domain, DNS, certificates, load balancer, health checks, WSS, network routes, egress and firewall rules |
| Operations | Terminal and test reports | Secrets Manager, least-privilege IAM, logs and alerts, dashboards, audit trail, budget alarms, incident owner |
| Admin | Local tests | Separate identity provider with MFA and allowlist, assignment controls and decision audit |
| Android | Debug APK | Permanent package ID, staging and release variants, upload key, Play App Signing, signed AAB and Play Console |

Supabase optional hai. Current target RDS hai. Supabase ko replacement banane se pehle roles, extensions, migrations, RLS aur connection pooling verify karna hoga. Google Sign-In optional hai. Add karna ho toh OAuth clients, package and signing certificate registration, Android Credential Manager, backend ID-token verification, account linking and existing session issuance implement karo. Firebase Auth aur Firestore current architecture ki requirement nahi hain.

## 6. Deployment order

1. Local journey pass karo. [Local guide](quality/evidence/LocalSession.md) aur [gap register](quality/evidence/TRACK_D_INTEGRATION_GAPS.md) update karo.
2. Testers ke liye isolated staging plan approve karo. D22 ka Mumbai staging ceiling USD 100/month hai. Actual cost estimate banao. Alert ko hard cap mat samjho.
3. Terraform mein existing VPC, subnets, bucket, RDS, ECR, cluster, KMS, role and budget declarations review karo. Routing, ingress, service definitions, task definitions, permissions, secrets and monitoring complete karo. Existing cluster declaration se app automatically deploy nahi hoti.
4. Backend mein stage/prod storage wiring, separate validator, worker environment gates and real mail/push adapters complete karo. Test restrictions blindly remove mat karo. Production image mein local tools aur credentials isolate karo.
5. Same reviewed revision se image build, scan, SBOM and immutable digest record karo. Registry mein publish after approval. Backup verify karke migrator run karo, then compatible services roll out karo. API HTTPS health, WSS and queue readiness check karo.
6. Staging Android build ko staging origin se connect karo. Test real devices and two accounts including push, email, upload and deletion. Verify no debug trust in release. Run load, backup restore, rollback and incident drills.
7. First build and testing ke baad UI polish karo. Regression and accessibility repeat karo. Release package, version, signing, shrinker, mapping file, dependency checks and 16 KB compatibility verify karo.
8. Privacy policy, terms, account-deletion page, support email, retention, Data Safety, target audience, content rating, app access instructions, listing, icon, screenshots and testing tracks complete karo.
9. P1 peer monitoring and P2 device enforcement need clearance for the planned scope. Keep restricted capabilities off until approved. P3 covers operator, budget, infrastructure, keys and release authorization. See [release gates](ops/runbooks/go-no-go/README.md).
10. Production backend separately provision karo. Signed AAB test track se staged rollout tak le jao. Crash rate, API latency, failed jobs, delivery and costs monitor karo. Regression par rollout halt aur compatible prior image restore karo. Destructive schema downgrade avoid karo.

No live account, deployment, billing, publication or signing state is inferred from the presence of code.
