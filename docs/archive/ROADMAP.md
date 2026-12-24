> **Historical reference** · These notes use the original development milestones and host configuration. See the [Phase 1 release](../../README.md) for current features and setup.

# Kairo development roadmap

Private Senyu MVP · Development sequence · 2026-12-14

[Product scope](REQUIREMENTS.md) · [Domain rules](BUSINESS_LOGIC.md) · [Technical design](Architecture.md)

The first release should take a user from Gmail consent to a trustworthy timeline, actionable mobile reminders and recoverable private records. **The release gate covers the whole workflow.** **Phase 1 verified with synthetic data. Phase 2 has completed a first live import. Remaining live Gmail checks are deferred to Phase 8 after development. Synthetic Phase 5 experiments are underway.** See [verification evidence](PROGRESS.md) and [setup](DEVELOPMENT.md).

Use phases as dependency gates. Each produces a demonstrable result and tests that remain in subsequent runs. The owner implements core logic and approves policy decisions. Codex can support repository work, fixtures, debugging and review. Estimate dates after measuring delivery of the first end-to-end sync slice and confirming available development time.

## 1. Build order

| Phase | Depends on | Demonstration |
|---|---|---|
| 0 · Decisions and feasibility | Source review | Agreed stack, LAN boundary and verified host inventory |
| 1 · Foundation | 0 | Two isolated accounts, one durable job, responsive shell |
| 2 · Observe | 1 | Gmail import, incremental sync, restart and recovery |
| 3 · Record and correct | 1, synthetic intake contract from 2 | Manual and rule-driven application timeline with reversible changes |
| 4 · Commitments | 3 | Appointment revision, task completion and offer history |
| 5 · Understand | 2–4 | Shadow interpretation compared with labeled outcomes |
| 6 · Present and control | 3–5 | Usable daily dashboard, review, export and erasure |
| 7 · Notify and work offline | 2, 4, 6 | Closed-app Android push, safe deep links and offline summaries |
| 8 · Qualify and deploy | 0–7 | Restored, measured, privately deployed release |

Testing is manual-first. Use the scenario IDs below as a checklist and record brief results with the feature being tested. Automate selectively where repetition or concurrency makes manual checks unreliable. Keep security and data-integrity outcomes mandatory. No separate test harness or Google project guide is needed to start.

## 2. Work packages and exit criteria

### Phase 0 — Scope and Senyu inventory · Complete

- [x] Lock the [MVP stack](Architecture.md#1-system-shape) and accept the v0.1 scope. Select exact dependency versions during phase 1.
- [x] Develop and deploy on Senyu. Limit initial access to the local network. Defer off-LAN access.
- [x] Inspect host resources, Docker and local inference.
- [x] Use manual testing for most workflows. Defer detailed evaluation planning until phase 5 and Google project documentation until useful.

| Senyu check on 2026-12-14 | Observed result |
|---|---|
| OS and CPU | Ubuntu 26.04.1 LTS, Intel i5-12400F, 6 cores and 12 threads |
| Memory | 32 GB installed per owner, 30 GiB reported, 28 GiB available, 8 GiB swap |
| Storage | Main NVMe filesystem 807 GiB free of 937 GiB. Separate /data filesystem 219 GiB free of 220 GiB. Both are on Senyu. |
| Runtime | Docker Engine 29.10.2, Compose 5.8.1, Python 3.14.4, Node 26.15.0 |
| Inference | Ollama 0.40.22, Radeon RX 7600 with about 8 GB VRAM. Short qwen3:4b generation at 2,048 context reported 100% GPU placement. Output did not follow the requested format within six tokens. Model selection and accuracy remain open. |
| Network | No TCP listener observed on 80, 443, 5432, 8000 or 5173. Ollama listened on wildcard port 11434. Firewall reachability was not tested. |

**Exit.** The host is ready for scaffolding. Live HTTPS, OAuth, Android push and restore checks require later components. No server configuration changed during inventory.

### Phase 1 — Build the repository foundation

[Track steps 1.1–1.12 in the development log](PROGRESS.md#phase-1-progress)

- [x] Separate development and deployment Compose projects, volumes, credentials and hostnames. Start development on loopback.
- [ ] Before device testing verify LAN HTTPS and Android trust. Check Ollama port access before sending private content. Choose an off-host backup destination before live data.
- [x] Scaffold the [proposed layout](Architecture.md#2-code-boundaries), version locks, Compose development stack, containerized PostgreSQL, Django migrations, React shell, OpenAPI types and local setup instructions.
- [x] Add private account provisioning, login, logout, session protection, preference storage, owner-scoped repositories, database policies and two-user fixtures. Exercise foreign keys and pooled connection reuse.
- [x] Build job leasing, retry, command receipts, outbox, typed error responses, health checks and redacted metrics. Implement a harmless test command that survives a worker crash.
- [x] Provide lightweight local build and migration checks. Add focused automated regressions as needed. Start encrypted backup and isolated restore scripts. Implement account freeze and cleanup primitives before real data.

**Exit.** A clean checkout starts from documented commands. Two users see independent empty dashboards. A repeated command has one effect. A killed worker resumes. No credentials appear in logs or API responses.

### Phase 2 — Observe Gmail reliably

The [Google test launch](DEVELOPMENT.md#gmail-integration-test-on-senyu) yielded 14 parsed messages on 2026-12-16. All 14 fetch jobs and both sync jobs succeeded. Verify completeness against known messages and test live Pub/Sub delivery independently.

**Owner decision · 2026-12-18.** Continue development and synthetic AI experiments now. Run remaining live verification only after full development, as part of [Phase 8](#phase-8--qualify-and-operate-the-private-release). This deferral leaves the release criteria intact.

[Offline demo and checks](DEVELOPMENT.md#phase-2-offline-mailbox) cover simulated listing, history, watch renewal, pull acknowledgment, recovery and normalization. Keep the corresponding live integration items open until verified with an authorized test account.

- [x] Build fake Gmail and Pub/Sub adapters first. Exercise pagination, duplicate delivery, delayed changes, lost notifications, quota limits, token revocation and expired history.
- [ ] Configure the private Google project, scopes, redirect and Pub/Sub permissions without a separate setup guide. Add consent and OAuth callback, mailbox identity, credential encryption and reconnect. Separate pause ingestion, pause automation, disconnect and sign-out. Display connection health and import controls.
- [ ] Implement bounded initial listing, watch anchor, per-page checkpoint, durable source work, incremental history, watch renewal, pull acknowledgement, periodic catch-up and manual resync. Test a new message arriving during import.
- [ ] Add safe MIME normalization, quoted and forwarded attribution, sent/archive handling, unsupported attachment flags, unavailable sources and authorized manual reprocessing. Discard unrelated content. Keep automatic domain writes disabled.
- [x] Complete first live Gmail authorization, watch registration, import and parsing.
- [x] Compare all eight eligible synthetic IDs against the completed discovery window. Interrupt each listing and history page before commit, retry and simulate expired history. Verify the recovery indicator and stale worker protection.

**Exit.** Interrupt each page and cursor boundary, restart, then expire the cursor. Recover available messages without duplicate work effects. Show unresolved gaps, failed jobs and last success accurately. Revocation blocks further reads. Reconnecting a different mailbox never inherits old progress.

### Phase 3 — Make the timeline authoritative · Complete for synthetic intake

- [x] Add [manual application tracking and synthetic previews](DEVELOPMENT.md#application-tracker), overview, list, board, review queue, archive, version checks and owner-scoped edit history.

- [x] Verify [one synthetic interview invitation](PROGRESS.md#2026-12-19--first-shadow-interview-proposal) in shadow mode with exact field positions, an optional application ID and a source revision.
- [x] Build process, party, identifier, evidence, event, correction and review migrations. Add manual create, edit, archive, timeline and evidence views. Render partial information honestly.
- [x] Automatically create or update an application when evidence supports a unique outcome. Link each event to the original Gmail message. Use thread history and retrieve related applications across threads by application ID, employer, role and timing. Test two concurrent roles at one employer. Leave conflicting matches unassigned for optional review without blocking other mail.
- [x] Preserve manual corrections on replay and use corrected links in future retrieval. Verify undo and reassignment without requiring per-message approval.
- [x] Implement BL-04 matching and BL-05 conversion with explicit evidence first. Cover agencies, several roles, new attempts, cross-thread links, recently closed records, conflicting IDs and unassigned evidence.
- [x] Implement event families and BL-07 transition guards as pure functions. Use table-driven cases for active, parallel, terminal, reopened and user-corrected states. Vary receipt order independently of effective time.
- [x] Build atomic command handling with owner serialization, stale version checks, scoped manual overrides, review grouping and effect dependencies. Add impact preview, approve/edit/reject/dismiss, reassign, unlink, merge, split and compensating undo.
- [x] Add a [deterministic synthetic path](DEVELOPMENT.md#phase-3-timeline-demo) for acknowledgments and invitations through a shared validator. Race creation attempts, duplicate delivery and a manual correction. Check cross-thread association, held rejection, replay, reassignment and undo.
- [x] Extend validated intake beyond the synthetic templates, including independent effective dates, multiple facts per message and corrected candidate associations. Keep shadow classification separate until qualified.

**Exit verified 2026-12-19.** The [extended demo](DEVELOPMENT.md#phase-3-timeline-demo) and [regression cases](../../backend/kairo/applications/test_timeline.py) cover a single evidence-backed acknowledgment, a correctly linked new thread and a held ambiguous rejection. Replay preserves user changes. Undo retains independent later events. These checks run without Ollama. Gmail link construction uses synthetic provider IDs in tests. Real mailbox navigation and live processing remain deferred to Phase 8.

### Phase 4 — Track commitments independently of stage · Complete for synthetic intake and manual records

- [x] Add safe textual calendar parsing, appointment identities, tentative alternatives, revision history, links, locations, rounds, cancellation and elapsed status. Test daylight-saving gaps, overlaps and unknown zones.
- [x] Implement task identity, deadline revisions, explicit sent-message fulfillment, completion, dismissal, reopening and derived overdue. Retain continuing obligations on terminal transitions.
- [x] Store attributed compensation statements, ranges, periods, components, conditions and amendments. Distinguish offer receipt, acceptance, negotiation and hiring confirmation.
- [x] Add detail panels, manual edits and review previews. Generate and invalidate reminder intents with a test clock. Extend merge, reassignment and reversal tests to every dependent entity.

**Exit verified 2026-12-19.** The [commitments demo](DEVELOPMENT.md#phase-4-commitments-demo) and [controlled-clock tests](../../backend/kairo/applications/test_commitments.py) cover replay after rescheduling. Only the new revision remains active. Two pending tasks coexist. A passed deadline changes urgency only. An attachment-only offer or unclear zone exposes missing evidence.

### Phase 5 — Evaluate intelligence in shadow mode

- [x] Run the initial local Qwen3 4B experiment on synthetic parsed mail. See [results and commands](../evaluations/README.md). No access to real mail or domain writes.
- [x] Compare Qwen3 4B, Qwen3 8B and GPT-OSS 20B on the [300-message synthetic benchmark](../evaluations/MAILBOX.md). Capture strict evidence checks, provisional extraction results, latency and errors in the evaluation dashboard.
- [ ] Independently review labels, expand negative and assessment examples, and test role-specific outcomes on new held-out messages. Two multi-role test cases still produced a single offer.
- [ ] Establish a rules-only discovery baseline including digests, personalized outreach, templated mail, mixed claims, adversarial instructions and quoted text. Measure false negatives before adding exclusions.
- [ ] Build bounded owner-scoped candidate queries with correction history and expansion on ambiguity. Measure whether the right process was retrieved separately from whether the final match was correct.
- [ ] Extract a shared provider adapter from the existing Ollama evaluation code. Version reasoning settings, prompt, schema, model and retrieval context. Preserve strict proposal validation, source checks and failure tests. See [evaluation decisions and adapter design](../evaluations/README.md).
- [ ] Compare no context with structured lookup on synthetic Phase 3 histories. Measure candidate recall, false merges, owner isolation and latency before deciding whether semantic retrieval improves matching.
- [x] Connect newly parsed Gmail sources to an [opt-in local interpretation worker](DEVELOPMENT.md#optional-gmail-shadow-mode) using Qwen3 8B v2 and expose aggregate label counts in Settings. Verified with automated tests and a synthetic local model check.
- [ ] Run end-to-end shadow processing without mutating recruitment data, opening user reviews or sending alerts. Compare decisions to labels. Exercise timeout, malformed output, fabricated facts, prompt injection, overload and unavailable inference.
- [ ] Implement per-category automation flags, global pause, bounded retries and fresh validation on resume. Run approved categories against synthetic data through the real command path.

**Exit.** Publish the evaluation report described below. Unsupported claims cannot mutate state. Demonstrate that sync and manual edits remain responsive during an inference outage. Keep unqualified categories in shadow or review.

### Phase 6 — Complete daily workflows and data controls

- [ ] Build mobile priorities, pipeline, desktop Kanban, filters, search, detail timeline, evidence navigation, review inbox and operational recovery controls. Include empty, loading, stale, partial, unavailable and retry states.
- [ ] Implement BL-16 statistics. Test totals after merge, conversion, archive, deletion, correction and reopening. Cover historical offers versus current stage, unknown start dates, cohort versus activity dates and undefined rates.
- [ ] Finish settings for time zone, mailbox, import, automation, privacy, device preferences and reminders. Test keyboard flow, focus, accessible names, contrast, screen-reader output and touch sizes.
- [ ] Implement scoped JSON export, protected expiry, record deletion preview, optional suppression, shared evidence redaction, full erasure and backup exclusions. Exercise deletion while jobs are in flight and replay after deletion.

**Exit.** On a phone, find the next interview, inspect the evidence, resolve a disputed association and complete a task. Export one user's history and erase their records. Verify another user's unchanged data and an unchanged Gmail mailbox.

### Phase 7 — Deliver timely notices and offline access

- [ ] Implement in-app history, significance rules, historical suppression, quiet hours, reminder offsets, revision checks, retry and supersession. Test import, outage catch-up, automation pause and overlapping reminder windows with a controlled clock.
- [ ] Add manifest, icons, service worker, install guidance, explicit permission, subscription rotation/removal, generic previews, authenticated deep links and per-device dispatch records. Test denied permission, expired subscriptions, retries and deleted targets.
- [ ] Cache the static shell and explicitly permitted IndexedDB fields. Disable offline writes. Test server outage, stale snapshots, offline sign-out, multiple tabs, account switch and cache migration across a service worker update.
- [ ] On physical Android Chrome, close the installed PWA, trigger a current interview, tap through sign-in and replay the message. Repeat on the LAN and check the unavailable state away from the LAN. Verify responsive desktop Chrome and Edge.

**Exit.** Capture real-device evidence of the correct authorized record opening with one logical notice. Demonstrate that stale reminders never dispatch in the test suite, in-app history survives permission loss and a second account cannot view cached data.

### Phase 8 — Qualify and operate the private release

**Live sample evidence · 2026-12-18.** [100 message run](PROGRESS.md#2026-12-18--live-mailbox-test-completed) verified recipient coverage, Pub/Sub acknowledgments and recovery after removal from Spam. Repeat on the release build. Controlled outages and access changes remain untested live.

**Deferred Phase 2 live verification · run after full development, before release.** Use dedicated authorized accounts, [synthetic test mail](GEMINI_TEST_EMAILS.md) and sanitized evidence. Keep AC-10 and AC-11 open until verified.

- [ ] Start PostgreSQL and the Gmail stack. Confirm connection, watch renewal, import interval and [known recipient IDs](DEVELOPMENT.md#checking-known-message-ids), including sent and archived mail. Check exclusions, gap visibility and failed jobs.
- [ ] Verify live Pub/Sub delivery and acknowledgment independently of periodic catch-up. Include arrivals during import and repeated hints.
- [ ] Restart after downtime, miss a notification and exercise expired history recovery. Verify restored coverage and no duplicate effects.
- [ ] Test ingestion pause, automation pause, resume, manual sync and sign-out separately. Check deferred changes and notification suppression.
- [ ] Revoke consent, confirm reads stop, reconnect the same account, then disconnect and switch accounts. Verify that prior progress and records stay isolated.

**Release qualification**

- [ ] Deploy pinned images to an isolated Senyu environment. Test upgrade from the prior schema, rollback, key rotation, worker loss, provider outage, low storage, backlog recovery and operator alerts.
- [ ] Run all acceptance and regression cases, including cross-owner probes for search, jobs, model context, export, deep links, subscriptions, logs and offline cache. Complete accessibility, performance and privacy reviews.
- [ ] Restore an encrypted backup predating a deletion into isolated containers. Apply exclusions before enabling traffic. Check evidence, manual corrections, pending work, cursors and notices. Measure data loss and recovery duration. Record exceptions and repeat after fixes.
- [ ] Document setup, deploy, rollback, backup/restore, watch renewal, reconnect, stuck jobs, alert failure, model rollback, data export and erasure. Attach sanitized test reports and decision records to the release.
- [ ] Start private operation in shadow mode. Compare authorized samples to expected results, then enable qualified low-consequence categories first. Evaluate consequential categories separately. Revalidate pending work and keep a category kill switch.

**Exit.** Owner reviews release evidence and unresolved risks. Release only when all mandatory scenarios and approved targets pass, backups are restorable and live end-to-end automation has been demonstrated safely. Public onboarding remains disabled.

## 3. Decision register

The defaults below guide implementation experiments. Record approvals in the owning specification and technical consequences in decision records. Do not silently promote benchmark targets to commitments.

| Decision | Working assumption or question | Resolve before |
|---|---|---|
| D-01, D-03, P-01 | One Gmail mailbox per user, adjustable 30-day history, sent and archived included, drafts/spam/trash excluded automatically | Phase 2 live import |
| D-02, P-02 | Separate opportunities, conversion on confirmed candidacy including selection interview | Phase 3 conversion |
| P-03, P-13 | Nonlinear phases, explicit reopening and hiring evidence, no inactivity closure | Phase 3 transition approval |
| D-04, P-04 | Body and safe textual calendar data, review material unsupported attachments | Phase 2 parsing and phase 4 calendar tests |
| D-05, P-05 | Choose evidence, log, export, suppression and backup lifetimes, restore exclusions and full-erasure disclosure | Before storing real personal data |
| D-06, P-06 | Confirm BL-14 categories, 24 h/1 h interview and 24 h/2 h deadline offsets, quiet hours opt-in | Phase 7 live dispatch |
| D-07, P-07 | **Decided.** LAN only. Validate DNS, HTTPS and redirects on Senyu | Phase 0 complete, verify in phases 1–2 |
| D-08, P-08 | Minimal read-only snapshot, shared-device limitations and supported browsers | Phase 7 cache rollout |
| D-09, P-09 | Use shadow results to enable automation by category and evidence threshold. Routine updates require no individual approval | Before each live automation change |
| D-10, P-10 | Agree representative workload and evaluation protocol, then ratify measured service and quality goals | Protocol in phase 5, targets before phase 8 sign-off |
| D-11, P-11 | Private use, explicitly authorized test users only, Google policy review | Before real consent and any future distribution |
| P-12 | Separate ingestion and automation pause, existing reminders continue, archive changes visibility only | Phases 2–3 and phase 7 replay tests |
| P-14 | Preserve date-only deadlines, withhold precise overdue/reminder behavior without supported zone/time | Phase 4 date rules |

## 4. Test ownership and traceability

Each row assigns a primary verification phase. Keep earlier tests running throughout development. For each case record the source ID, fixture, execution command or manual protocol, expected result, observed result and evidence location. AC identifiers refer to [requirements section 5](REQUIREMENTS.md), T identifiers to [business logic section 18](BUSINESS_LOGIC.md).

| Phase | Functional and domain coverage | Release scenarios | Regression fixtures |
|---|---|---|---|
| 1 · Ownership | FR-01, BL-01, BL-13 | AC-15 repeated through phase 8 | T28 |
| 2 · Intake | FR-01, FR-02, FR-03, BL-02, BL-13 | AC-10, AC-11 | T22, T33, T38 |
| 3 · Identity, history and correction | FR-04, FR-05, FR-08, BL-03, BL-04, BL-05, BL-06, BL-07, BL-12, BL-13 | AC-01, AC-02, AC-03, AC-05, AC-06, AC-12, AC-16 | T01–T06, T08, T09, T20, T21, T25, T26, T32, T39 |
| 4 · Commitments | FR-06, FR-07, BL-08, BL-09, BL-10 | AC-07, AC-20 | T10–T19, T31, T34, T40 |
| 5 · Interpretation | FR-03, FR-08, BL-11, BL-18 | AC-08, AC-09 | T07, T23, T24, T30 |
| 6 · Presentation and control | FR-10, FR-12, BL-12, BL-15, BL-16 | AC-19 | T27 |
| 7 · Delivery and offline | FR-09, FR-11, BL-14, BL-15 | AC-04, AC-13, AC-14, AC-17 | T29, T36, T37 |
| 8 · Recovery and full regression | All functional requirements, BL-17, BL-18 | AC-18 and rerun AC-01–20 | T35 and rerun T01–T40 |

| Quality requirements | Evidence required |
|---|---|
| NFR-01, NFR-02, NFR-03 | Two-owner negative tests, session and input abuse tests, encrypted secret inspection, log/cache and retention checks |
| NFR-04, NFR-07 | Crash and replay matrix with one logical effect, traceable decisions and safe compensations |
| NFR-05, NFR-06 | Senyu latency, resource peaks, backlog age and drain measurements under normal and degraded load |
| NFR-08, NFR-09 | Demonstrated health indicators and operator alerts, dated restore report and measured recovery |
| NFR-10, NFR-14 | Core workflow accessibility review, browser/device matrix, approved network paths and offline failure tests |
| NFR-11, NFR-12 | Repeatable migration/deploy/rollback, traceability report, private OAuth readiness and policy review |
| NFR-13 | Versioned held-out evaluation with counts, failure analysis and rollout decision per category |

## 5. Measurement and release rules

**Mandatory checks.** All deterministic invariants, critical security tests, AC-01 through AC-20 and T01 through T40 must pass. A cross-owner disclosure, unsafe automatic mutation, duplicate logical effect or resurrected account blocks release. Disable affected automation, preserve pending work, fix the cause and rerun regression. A high aggregate model score cannot waive a failing invariant.

**Evaluation protocol.** Freeze labels and separate related threads, templates and attempts across tuning and held-out sets to limit leakage. Include rare terminal events, ordinary mail, ambiguous gold cases, reordered evidence and malicious content. Record dataset revision, rules, prompt, model digest, retrieval settings, hardware, counts by class and errors. Report ambiguous cases against expected abstention. Use undefined for empty denominators.

| Measure | Calculation or test | Provisional target |
|---|---|---|
| Discovery recall | Relevant discovered / all relevant | ≥95% |
| Discovery precision | Relevant discovered / all predicted relevant | ≥90% |
| Automatic match precision | Correct automatic associations / all automatic associations, with new creations reported separately | ≥98% |
| Unsafe mutations | Unsupported effects in curated regression | Zero |
| End-to-end latency | Provider receipt to committed record for current eligible messages under agreed healthy load. Report delayed provider delivery, backfill and outages separately. | p95 ≤2 minutes |
| Online reads | Client request to usable response for home, list and detail on agreed network | p95 ≤1 second |
| Recovery | Last recoverable data age at simulated failure and elapsed time until verified usable service | Daily backup, RPO ≤24 h, RTO ≤4 h |

Also report eligible decisions automatically resolved / all eligible decisions, review and abstention rates, candidate recall, false merges and splits, per-field extraction accuracy including unknowns, duplicate effects, model calls per message and resource cost. Compare identical workloads with and without inference. Record load, sample size, queue age, processing time, CPU, RAM, VRAM and disk peaks. Re-run after any rule, prompt, model or retrieval change.

## 6. Beyond the private MVP

Defer multiple mailboxes, other providers, OCR, calendar writes, offline editing, native clients, advanced analytics and commercialization. Automated job applications, email sending and mailbox modification remain outside scope. Public distribution needs a separate consent, verification, security, privacy and deletion review. No roadmap phase authorizes an external recruitment action.
