> **Historical reference** · These notes use the original development milestones and host configuration. See the [Phase 1 release](../../README.md) for current features and setup.

# Kairo development log

## 2026-12-22 · Automatic tracking for controlled Gmail tests

[Tracking controls](DEVELOPMENT.md#automatic-gmail-tracking) now connect Gmail interpretation to persistent application histories. The mailbox switch defaults off. Evidence, projection, application changes and the interpretation result commit together under the owner and worker locks. Explicit backfill is separate from tracking future mail. Migration mailbox.0005 applied on Senyu.

116 Django tests passed along with frontend lint and build, runtime checks, worker recovery and isolation. Queue tests simulated the Gmail transport. In a separate rolled-back transaction the local models processed a synthetic acknowledgment, two interviews and an offer without a seeded application. One card retained four events, two appointments and salary terms. Chromium at 390 and 1366 pixels exercised the controls and card using intercepted responses from this test. No personal mailbox was connected or automatically imported. The previous 78-message live run measured seeded matching only.

Next verify supported creation and updates on fresh, authorized test messages with natural variations, out-of-order arrivals, concurrent roles and manual decisions. Privacy, erasure, backup and live recovery qualification remain open.

## 2026-12-22 · Live Gmail continuations scored

The controlled run verified all 78 follow-ups and recorded 82 mailbox acknowledgments, zero duplicate observations and a 36.4 second p95 from send attempt to score. Of 78 follow-ups, 37 linked by thread, 36 by employer and role, four by model suggestion and one needed review. All 77 assigned links matched the known source. Fifteen classification decisions were labeled review independently of the link decision. This is a previously seen synthetic set with 25 seeded jobs.

The [read-only preview](DEVELOPMENT.md#read-only-gmail-preview) exposes live test histories and a separate shadow inbox. Automatic classification and link suggestions apply to newly parsed emails for the configured owner when automation is unpaused. No personal account was connected and no personal application was modified. Independent accuracy, consent policy, retention, erasure, recovery and backup gates remain open.

110 Django tests passed with runtime owner isolation and worker recovery. Chromium checked mobile and desktop layouts against intercepted API responses from the owner-scoped history and preview views.

## 2026-12-22 · Live follow-up test prepared

The [follow-up sender](DEVELOPMENT.md#live-follow-up-test-on-senyu) uses the original sender and test receiver for 78 continuations. It checks recipient-side sync, resolves reply headers from received messages and compares predicted links with expected histories. The isolated test scorer uses Qwen3 8B v2 for classification, EmbeddingGemma for retrieval and GPT-OSS 20B for ambiguous associations.

109 Django tests passed. Local checks verified 78 MIME messages including 38 replies. Chromium checked preview, search and a mocked authorization request at 390 and 1366 pixels. A three-message in-memory smoke check exercised the local models. Live delivery requires browser consent. No live scores are claimed here.

## 2026-12-22 · Phase 5 synthetic history replay

The [history dashboard](DEVELOPMENT.md#synthetic-history-replay) groups 103 synthetic messages across 25 seeded job histories. No follow-ups were sent. Gmail ingestion and live tracker automation remain separate. The 78 queries include 40 new threads and 38 replies. Six methods were replayed in chronological order on Senyu.

| Method | Correct | Wrong | Review |
|---|---:|---:|---:|
| Thread and employer/role rules | 69 | 0 | 9 |
| Thread-aware keywords | 71 | 7 | 0 |
| EmbeddingGemma alone | 45 | 33 | 0 |
| Hybrid rank with rules | 75 | 3 | 0 |
| Hybrid with Qwen3 8B | 76 | 2 | 0 |
| Hybrid with GPT-OSS 20B | 76 | 0 | 2 |

The last two methods call the model only when rules abstain. Earlier decisions change later candidates. GPT-OSS made five calls and left two messages in the same thread for review. A temporary replay with two manual assignments retained all 78 expected associations. The owner copy retains the original queue.

The isolated regression run passed 108 tests, runtime isolation and worker recovery. Chromium checked the evaluation build at 390 and 1366 pixels with intercepted requests. A separate Django API replay used the actual local models and temporary files.

**Next** test independent histories with new applications, repeated attempts, same-employer roles, unrelated messages and misleading threads. This is a development set with known seeds and templated subjects. The demonstration does not validate automatic application creation, field extraction, reminders or real mailbox writes.

## 2026-12-19 · Phase 4 exit verified

**Next task — Phase 5 shadow evaluation.** Validate extraction and retrieval on independently labeled synthetic histories. Compare no context with structured matching, including schedule revisions, task fulfillment and multi-role decisions. Keep automatic Gmail writes off.

- Applied applications.0005_commitments in development. The [Phase 4 demo](DEVELOPMENT.md#phase-4-commitments-demo) adds appointments, tasks, amended compensation and planned reminders to Willow Works. The dashboard shows upcoming commitments and review issues. Saved records support manual revisions and previews.
- Verified independent task deadlines, ambiguous zones, daylight-saving transitions, reschedule and cancellation, partial offers, explicit acceptance, negotiation, amendments and terminal obligations. Related revisions move together on correction and undo. The runtime check repeats the demo and verifies reminder counts and cross-owner isolation.
- Passed 100 Django tests. Chromium at 390 and 1366 pixels exercised correcting a source zone, completing a task, canceling an appointment, adding compensation, approval, split and merge. Checks used the built frontend, local request routing, the Django test client and rolled-back PostgreSQL transactions.
- Mail extraction remains limited to the synthetic intake contract. Recurring calendar rules require review. No live Gmail access, external actions or notifications. Delivery remains Phase 7 work.

## 2026-12-19 · Phase 3 exit verified

**Next task — Phase 4 commitments.** Start with appointment identity, explicit time zones, rescheduling and cancellation. Replay the original invitation after a reschedule and verify that only the latest appointment remains active.

- Applied applications.0004_processes in development. [Extended demo](DEVELOPMENT.md#phase-3-timeline-demo) covers nine synthetic messages, ten facts and four applications, plus a separate recruiter opportunity and an unassigned rejection. No personal mailbox access or live tracker writes.
- [Rules](../../backend/kairo/applications/rules.py) cover subject and body evidence, effective chronology, parallel phases, explicit outcomes and reopening. [Matching](../../backend/kairo/applications/timeline.py) distinguishes agencies, clients, candidate IDs, requisitions, attempts and corrected associations. [Corrections](../../backend/kairo/applications/corrections.py) support versioned previews, edit, approval, rejection, dismissal, reassignment, unlink, merge, split and compensating undo. Party and identifier facts live on source events. The review queue groups unassigned facts.
- Passed 88 Django tests. Chromium exercised approval, split and merge at 390 and 1366 pixels using the production frontend build and Django test client with rolled-back PostgreSQL transactions. The checks used a test login and local request routing. Gmail URL formation and missing-source handling used synthetic references. No live Google navigation tested.
- Phase 3 uses deterministic formats on a disconnected synthetic mailbox. Keep Gmail shadow results separate. Evaluate broader model coverage and retrieval in Phase 5 and qualify live automation in Phase 8.

## 2026-12-19 · Phase 3 synthetic timeline

- Applied applications.0003_timeline to development. The [timeline demo](DEVELOPMENT.md#phase-3-timeline-demo) runs on demand without Gmail or Ollama. It creates two Northstar Labs applications, matches a new-thread interview by application ID and holds an ambiguous rejection unassigned. It uses a disconnected synthetic mailbox and excludes personal records and frozen previews.
- Added owner-scoped event and correction records, source revisions, exact spans, chronological stage projection, preview and version checks, reassignment, unlink, dismissal and one-step compensating undo. Manual stage edits take priority over older evidence. The UI shows source text from the synthetic fixtures and review counts.
- All 76 Django tests and the full regression run passed, including concurrent deliveries with a manual stage edit, worker crash recovery and cross-owner checks. Added the missing runtime grants for tracker tables and verified replay and dismissal under the runtime role.
- Exercised the demo command in a rolled-back development transaction. Browser checks at 390 and 1366 pixels used the generated synthetic collection with mocked session and correction responses. No personal mail processed or live automation enabled.
- **Next** expand the event and transition rules, distinguish agencies and reapplications, support opportunity conversion, and build merge and split with dependency-aware reversal. Evaluate corrected candidate retrieval before qualifying live automation. Phase 3 remains open.

## 2026-12-19 · First shadow interview proposal

- Verified one synthetic MIME invitation through local Qwen3 8B v2. The [shadow extractor](../../backend/kairo/intelligence/extraction.py) checks a single explicit invitation format. It records exact positions for employer, role, stage and optional application ID. The worker binds the proposal to the owner-scoped Communication ID and revision, which identify the underlying mailbox and Gmail message. A user-facing Gmail link is still pending.
- 67 automated tests passed, including a fake mailbox worker run, missing fields, competing IDs, mixed roles and an incomplete role match. The title heuristic has limited vocabulary and can send single roles to review. The frozen evaluation is unchanged. No personal mailbox access or automatic application writes.
- **Next** build owner-scoped candidate lookup across threads using synthetic histories. Test competing roles, conflicting IDs and corrected links. Expand extraction beyond the first wording and compare retrieval against no context before enabling any tracker writes. Keep live verification on the dedicated account until the Phase 8 checks pass.

## 2026-12-18 · End-of-day handoff

**Next task — structured extraction and Gmail references.** Start with one synthetic interview invitation. Extract the employer, role, application ID when present and proposed stage. Link the event to its original Gmail message and verify each extracted fact against the source. Test missing fields and multiple roles before connecting extraction to tracker writes.

### Current state

- **Gmail** — Verified delivery and ingestion for the first 100 generated emails. The evaluation dataset grew to 300 synthetic messages. Remaining live Gmail checks are deferred to [Phase 8](ROADMAP.md#phase-8--qualify-and-operate-the-private-release).
- **Local AI** — Qwen3 8B with prompt v2 and rules scored 63/75 (84%) on the frozen test split. Reuse the [saved evaluation](../evaluations/README.md). Two multi-role messages were misclassified as single offers, a regression case for extraction and matching.
- **Tracker** — Manual tracking and the UI are available. The separate interpretation worker can classify newly parsed messages in opt-in shadow mode. All 65 automated tests passed. Live inference is off. The full Gmail-to-model path still needs verification on the dedicated test mailbox.

### Owner decision · Autonomous tracking

Routine application creation and stage changes should happen automatically without per-email approval. Each timeline event should link back to the original email. When evidence conflicts, leave the message unassigned for optional review and continue processing other mail. Manual corrections take precedence on replay and inform future matching.

### After structured extraction

1. Retrieve candidate applications across the same or different Gmail threads using application IDs, employer, role and timing. Test concurrent roles at one company and a recruiter switching threads.
2. Compare structured retrieval with no context on synthetic histories before trying embeddings. Measure missed matches and false merges. Reuse the shared classifier and keep prompts and models interchangeable for future evaluations.
3. Validate automatic creation and stage updates against synthetic scenarios. Confirm that replaying an email cannot duplicate an event or overwrite a correction.
4. Surface the evidence timeline, reassignment, merge, split and undo in the UI. Verify dashboard and reminder updates end to end.

RAG and automatic tracker writes are still pending. Keep personal mailbox testing on hold until the remaining checks pass.

## Opt-in Gmail shadow classification

Applied mailbox.0004_shadow to development. [Shadow mode](DEVELOPMENT.md#optional-gmail-shadow-mode) uses the shared Qwen3 8B v2 classifier in the interpretation queue. Settings shows aggregate labels. The local model identified a synthetic interview invitation with exact evidence positions. All 65 automated tests passed. The prompts, options and schema match the frozen benchmark. Live inference remains off and end-to-end Gmail verification is pending.

## Phase 3 · Application tracker

[Tracker instructions](DEVELOPMENT.md#application-tracker) · [Desktop](../images/overview.png) · [Mobile](../images/overview-mobile.png)

Applied applications.0001 and 0002 to development. Added manual records with owner policies and version checks, dashboard, searchable list, board, review, edit history and archive. The development preview uses 200 application-like samples and 100 review messages. No automatic writes from Gmail. Browser checks used real synthetic previews with mocked API responses at 390 and 1366 pixels. Backend tests cover owner isolation, conflict handling and demo overrides.

## Local AI evaluation on 300 synthetic messages

- [Dashboard and benchmark](../evaluations/MAILBOX.md) implemented. Run `./infra/eval-dev.sh` with the dataset owner. All 54 regression tests passed. Mocked browser checks covered mobile and desktop results, split selection, submission and export.
- Completed three development comparisons, six Qwen validation configurations and one final model run. Qwen3 8B v2 with rules scored 63/75 on the frozen test split. Two multi-role emails were classified as a single offer. Keep automation off. Labels are provisional. Only two unrelated examples and one assessment limit generalization.
- Next review the labels independently, expand rare and negative classes, then evaluate role-specific outcomes on fresh data. Retain the frozen split for regression. Continue to defer disruptive Gmail tests to Phase 8.

## 2026-12-18 · Live mailbox test completed

The owner started the [simulator](DEVELOPMENT.md#mailbox-test-sender-on-senyu). The worker generated 100 distinct bodies and removed its temporary sender token on completion. Live checks used read-only Gmail queries and owner-scoped database reads. No service shutdown was requested.

- By 09:59:38 UTC, the subscriber recorded 137 acknowledgments since batch start. The mailbox counters converged at 139/139. Notifications include other mailbox changes. The last successful discovery was 09:59:35 UTC. The watch expiry was December 25 at 09:37 UTC.
- Searched the recipient mailbox by sender and batch marker including Spam and Trash. Verified 100 unique markers, subjects, recipients and whitespace-normalized bodies against the local manifest. All were in Inbox and within the completed interval. Body whitespace differed in all 100. No missing or repeated markers.
- Matched recipient IDs to 100 ready sources and 100 successful fetch jobs, no retries or duplicate fetches. Total ready sources reached 114 including 14 preexisting. No outstanding or failed sync work at the snapshot.
- Gmail initially routed messages to Spam. Kairo excluded them and picked them up after the label changes. Gmail internal date to fetch completion took 9.18 seconds median, 131.6 seconds p95 and 341.6 seconds maximum. Seven exceeded 120 seconds. For the 62 arriving after Spam was clear at 09:47:37 UTC, median was 8.63 seconds, p95 14.83 and maximum 19.92. These timings exclude AI and downstream actions.
- This first batch preceded the 300-message evaluation above. Keep the private manifest under secrets. Disruptive live tests remain in Phase 8.

## Synthetic AI evaluation

**Owner decision · 2026-12-18.** Defer the remaining live Gmail tests until all development is finished. See the [Phase 8 checklist](ROADMAP.md#phase-8--qualify-and-operate-the-private-release). The live checks remain required before release. Keep recruitment writes off. The owner authorized a separate opt-in live simulator run for integration checks.

- Integrated local Ollama with synthetic MIME fixtures and a validated label and evidence response. Qwen3 4B scored 10/16 initially. After prompt changes and conservative review rules the pipeline matched 16/16 development cases and 7/10 fresh cases. See [evaluation notes](../evaluations/README.md).
- The subsequent 300-message evaluation selected Qwen3 8B. The 14B model performed poorly on Senyu according to the owner.
- [Gemini prompt](GEMINI_TEST_EMAILS.md) prepared for the separate test inbox seeding script. No messages sent.

## Phase 2 progress

### 2026-12-18 — Offline coverage and recovery

- Added a read-only sample check and exposed expired-history recovery, watch expiry and source outcomes in Settings. A stale worker can no longer record a quota error or revoke the connection after losing its lease.
- `./infra/check.sh` passed 35 Django tests, backend checks, frontend lint and build, worker crash recovery and runtime-role isolation. All eight eligible demo IDs matched the completed window, including one unrelated newsletter.
- Simulated rollback after each of four listing and three history pages, retried from saved checkpoints and expired the cursor. Reconciliation recovered the missed message with 16 references and 16 fetch jobs. No live Google calls, development database changes or inference.

### 2026-12-16 — First live Gmail import and shutdown

- The owner connected Gmail. At shutdown, PostgreSQL showed 14 ready sources, 14 successful fetch jobs and two successful sync jobs. No pending, running or failed sync jobs. Ready means parsed, with recruitment relevance still unknown. Full mailbox coverage has not been independently checked.
- Last successful discovery was 13:56 UTC. The stored watch expiry was December 23 at 13:40 UTC. A successful watch setup does not prove end-to-end Pub/Sub delivery.
- Stopped the Gmail launcher, Django, Vite, sync worker, scheduler and subscriber. PostgreSQL exited cleanly with its named volume retained. No Kairo ports remained open. Gmail remains authorized. Initial development data includes three pending maintenance tests and one expired maintenance test lease, left untouched.
- For a later live session, start PostgreSQL with `docker compose up -d --wait db`, then use `./infra/gmail-dev.sh`. Check connection health and catch-up after downtime. Reconnect if Google requires it. Restart any old Django shell before querying.
- Open Phase 2 checks include known fixture coverage, live notification delivery, restart, history expiry, revocation and switching accounts. See [the roadmap](ROADMAP.md#phase-2--observe-gmail-reliably).


### 2026-12-16 — Google integration before first consent

Batch B now includes Gmail OAuth with session state and PKCE, AES-GCM token storage, refresh and revocation, REST provider, pull subscriber and Settings controls. Applied mailbox.0003_credential in development. Local credentials, project and redirects were validated. ADC refresh and subscription consume permission were checked separately. No messages were pulled or mailbox access authorized by the agent.

The 30-test suite includes mocked provider responses. The isolated worker crash and mailbox smoke checks passed. Chromium exercised mocked consent navigation and pause/resume at 390 and 1280 px. Compose overlay configuration validated. This checkpoint preceded the live import recorded above. See [test launch](DEVELOPMENT.md#gmail-integration-test-on-senyu).


### 2026-12-16 — Offline Gmail intake

**Batch A verified with synthetic data.**  See [offline demo and design](DEVELOPMENT.md#phase-2-offline-mailbox). Keep AI decisions and model experiments collaborative.

- Applied mailbox.0001–0002 to development. Owner-scoped mailboxes, synchronization runs and source references use forced PostgreSQL policies and composite foreign keys. No fixtures were loaded into the development database.
- The isolated check ran 22 Django tests, including 1,000 references and 100 repeated changes yielding exactly 1,000 fetch jobs. Covered page rollback, expired page and history cursors, mail arriving mid-import, duplicate hints, silent changes, quota backoff, revoked access, pause during an in-flight read, stale lease rejection and owner isolation.
- The runtime-role demo exercises the registered sync handlers and replay against synthetic mail. T38 checks attribution only. AC-10 and AC-11 still require live provider verification. No Gmail credentials, private emails, AI calls or application records are involved.

## Phase 1 progress

[Phase 1 roadmap and exit criteria](ROADMAP.md#phase-1--build-the-repository-foundation)

**12 of 12 foundation steps complete with synthetic data.** [Setup and verification](DEVELOPMENT.md)

| Step | Task | Status |
|---|---|---|
| 1.1 | Repository structure | Complete |
| 1.2 | PostgreSQL with Docker Compose | Complete |
| 1.3 | Python 3.12 environment with uv | Complete |
| 1.4 | Django initialization | Complete |
| 1.5 | Django settings and PostgreSQL integration | Complete |
| 1.6 | Custom user model and migrations | Complete |
| 1.7 | React frontend initialization | Complete |
| 1.8 | Frontend and backend communication | Complete |
| 1.9 | Authentication and user isolation | Complete |
| 1.10 | Background job infrastructure | Complete |
| 1.11 | Dockerization and operational foundation | Complete |
| 1.12 | Manual verification and documentation | Complete |

## 2026-12-16 — Phase 1 verification on Senyu

- Applied accounts.0002 and work.0002–0003 to development. Fresh isolated Compose installation also passed. Runtime uses a separate non-owner PostgreSQL role. No deployment or access changes to the LAN.
- Ran infra/check.sh successfully. Seven tests passed plus the independent runtime-role and SIGKILL regression. A worker died during its first attempt with a shortened two-second lease. A new process completed attempt two with one delivered event and one completed receipt.
- AC-15 / T28 foundation checks passed for two synthetic accounts. Verified CSRF, login/logout, time zone isolation, foreign job 404, default-deny RLS, owner-qualified foreign keys, transaction context reset on the same database connection, repeated key replay and changed request conflict. Future domain, cache and export tests remain open.
- Ran the deployed scheduler and worker together. Checked HTTPS through Caddy with its exported CA, and Chromium login, empty dashboard, preferences and logout at 390 and 1280 px. Browser checks used a temporary certificate exception. Synthetic password absent from inspected application logs.
- Encrypted a synthetic database and restored offline. Counts matched two users, two jobs, two receipts and two events. No operational backup schedule or off-host destination selected.
- Before real traffic verify trusted LAN DNS, HTTPS and Android trust, Ollama access, Google authorization, retention and off-host backups. Keep Phase 2 fake-first. No live Gmail, AI or push integration yet.

## 2026-12-15 — Frontend and API connected

Developer confirmed manual testing through step 1.8. React Router and TanStack Query now power the application shell. The dashboard calls Django's health endpoint through the Vite proxy. Developer marked step 1.9 complete after Postman session testing. Resume at step 1.10. Confirm two-user isolation and worker recovery during final Phase 1 verification.

## 2026-12-14 — Phase 1, backend foundation and frontend scaffold

**Previous checkpoint at step 1.7.** The React and TypeScript project already exists. Keep npm and the existing package-lock.json for now. Skip Vite scaffolding and dependency selection until the current setup has been checked.

### Saved today

- Set up local PostgreSQL 17 in Compose with a separate application role and persistent volume.
- Configured the backend for Python 3.12 with uv, Django, REST Framework, Psycopg, drf-spectacular and Ruff. Split development and production settings and added environment loading.
- Added the custom UUID user, admin registration and first accounts migration.
- The developer confirmed Django checks passed, accounts.0001_initial was applied, and the database returned one user with a UUID primary key.
- React, TypeScript, Vite, React Router and TanStack Query are present. Frontend build and lint results are still unconfirmed.

### Original handoff

1. From the repository root, run the following on Senyu. Use npm ci first if dependencies are missing.

   ```bash
   cd frontend
   npm run build
   npm run lint
   npm run dev
   ```

2. Forward port 5173 if needed and verify the starter page in a browser. Port forwarding examples are in docs/helper_commands.txt.
3. Review the frontend choices before adding UI libraries. Next is step 1.8, connecting React to the first Django API endpoint.
4. Follow up on deferred Ruff findings, the shared DEBUG default, Django Admin login and ordinary-user permission checks. Two-user data isolation remains unverified.

Keep development and deployment on Senyu with LAN-only access. Work manually, one checkpoint at a time. The developer runs commands and delegates specific coding tasks. Keep credentials in the ignored root .env.
