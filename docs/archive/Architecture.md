> **Historical reference** · These notes use the original development milestones and host configuration. See the [Phase 1 release](../../README.md) for current features and setup.

# Kairo architecture

Selected stack and technical design for the private Senyu MVP · 2026-12-14

Read alongside [Requirements v0.1](REQUIREMENTS.md), [Business logic v0.1](BUSINESS_LOGIC.md) and the [delivery roadmap](ROADMAP.md). The stack in section 1 is agreed. Development and deployment run on Senyu with LAN-only client access (D-07 and P-07). Other policy defaults remain reviewable. The roadmap records when each decision matters.

## 1. System shape

Build a **Django modular monolith with PostgreSQL and a React PWA**. Run web requests, background work and scheduling in separate processes from one backend image. Keep the authoritative decision, its effects, audit and notification intent in one database transaction. A slow mailbox, model or push provider must leave ordinary reads and manual corrections available.

```mermaid
flowchart LR
    Phone[Android PWA or desktop] -->|HTTPS| Edge[Caddy and React assets]
    Edge -->|same origin API| API[Django REST Framework]
    API --> DB[(PostgreSQL)]
    Gmail[Gmail] -->|watch| Topic[Google Cloud Pub/Sub]
    Intake[Pull subscriber] -->|outbound pull| Topic
    Intake --> DB
    Timer[Scheduler] --> DB
    Worker[Workers by job type] <--> DB
    Worker -->|read and manage watch| Gmail
    Worker -->|bounded evidence| AI[Local Ollama]
    Worker -->|Web Push| Push[Browser push service]
    Push --> Phone
    DB --> Backup[Encrypted off-host backups]
```

Gmail change signals and device alerts are separate channels. An incoming Gmail signal can result in zero notices. A deadline reminder can fire without a new email.

| Choice | Why it fits now | When to reconsider |
|---|---|---|
| Django, Django REST Framework, Python | Sessions, migrations, transactional ORM and typed serializers in one codebase. Keep domain functions independent of HTTP and models. | Extract a service only after a measured scaling or isolation need. |
| React, TypeScript, Vite, generated OpenAPI client | One responsive client for Android and desktop. Shared server contracts and explicit offline rendering. | Revisit native clients only after documenting unmet PWA needs. |
| Containerized PostgreSQL | Relational constraints, transactions, indexed search, durable work and queryable history. Current rows plus decision history avoid rebuilding every screen by replay. | Add read projections if measured queries miss targets. |
| PostgreSQL jobs and transactional outbox | One durable commit covers work and business state. No Redis or Celery dependency initially. | If queue contention delays user reads after indexing and tuning, benchmark a separate broker with the same outbox and idempotent consumers. |
| Gmail watch with Pub/Sub pull and periodic history checks | Low idle load, no public webhook on Senyu. History checks recover dropped signals. | Increase polling temporarily during subscriber failure within provider quotas. |
| Rules, relational search and local Ollama | Cheap explicit evidence first. Model use is bounded, replaceable and independently measurable. | Test pgvector only against measured retrieval misses. External inference requires separate approval and privacy review. |
| Docker Compose, Caddy, private network | Reproducible single-host deployment with one HTTPS origin and few moving parts. | Revisit high availability if approved recovery objectives exceed single-host capability. |

## 2. Code boundaries

Proposed repository layout. Each backend module owns its writes. Use query functions for scoped reads and application services for commands. Keep provider clients behind interfaces that tests can replace.

```text
backend/
  config/                 Django settings, routes, process entry points
  kairo/
    accounts/             users, sessions, owner context, preferences
    mailbox/              OAuth, Gmail, watches, coverage, source identity
    intelligence/         normalization, retrieval, inference, proposal schemas
    recruitment/          processes, parties, evidence, events, stage rules
    commitments/          appointments, tasks, deadlines, compensation
    decisions/            validation, atomic commands, reviews, corrections
    notifications/        eligibility, reminders, notices, device delivery
    privacy/              export, retention, deletion, restore exclusions
    work/                 job leases, retry, scheduler, metrics
  tests/                  integration, concurrency and provider contract tests
frontend/
  src/                    routes, feature views, generated client, service worker
evaluation/               synthetic cases, labels, runners and result manifests
infra/                    Compose, proxy, backup, deployment and recovery scripts
docs/                     specifications, decision records and runbooks
```

Dependencies point from API and job handlers to command services, then to pure policies and scoped repositories. Pass an explicit owner, actor, clock and expected versions. Domain policies receive immutable facts and return proposed effects or reasons to abstain. They never contact Gmail, Ollama or a browser. Only the decision service commits recruitment changes. Privacy erasure is a separate privileged workflow with its own checks.

## 3. Storage and ownership

Use opaque UUIDs and non-null owner IDs on personal tables. Derive ownership from the authenticated session or a trusted persisted job. Disallow client-selected owners. Use composite foreign keys on owner and target ID for personal relationships, including evidence links and redirects. Enforce uniqueness within owner scope. Use PostgreSQL row-level security as a second boundary with transaction-local owner context, default deny and a non-owner runtime role without bypass rights. Test connection reuse between owners.

The scheduler and pull router need limited cross-owner discovery. Give them narrow database functions returning due job IDs or routing an authorized mailbox hint to work. No general access to recruitment content. Workers claim an ID and owner, set transaction scope, then reload and validate every referenced object. Keep migration and backup roles separate.

| Logical tables | Essential data and constraints |
|---|---|
| UserSettings, Mailbox, Credential | Zone, preferences, automation policy, provider account identity, state, generation, encrypted token and key version. Proposed one connected mailbox per owner. Preserve separate disconnected identities. |
| SyncRun, Coverage, Watch | Mode, requested interval, pending gaps, page checkpoint, base and committed history cursors, renewal expiry, last success, counters, failure reason. One active sync lease per mailbox. |
| Communication, Attempt | Unique mailbox and provider message ID, thread, direction, authored/received/ingested times, availability, disposition. Attempts carry input revision, rule/schema/model versions, run mode and error class. Minimize ignored-source data under retention policy. |
| Evidence, EventEvidence, Fact | Attributed source span or manual assertion, source revision, original wording where permitted, precision, availability and supersession. Many-to-many support across events. Allow unassigned evidence pending review. |
| Organization, Alias, Contact, ProcessParty | Original and normalized names, address, employer/agency/ATS/recruiter role per process. No global contact directory. |
| Process, ExternalIdentifier, Conversion, Redirect, DistinctPair | Application attempt or opportunity, separate status constraints, archive flag, version, start precision. Namespace identifiers by issuer, type, mailbox and attempt. One conversion target per opportunity. Preserve user-confirmed distinctions. |
| Event, EventSupport | Process, semantic family/type, occurrence identity, effective time, round, superseded event, accepted decision. Multiple sources may support one occurrence. Index process and effective time. |
| Appointment, ScheduleRevision, Slot, Obligation, DeadlineRevision | Stable appointment/task identity, evidence, status, alternatives, active revision pointer, calendar UID/instance, location, format, link, requester and deliverable. Enforce one current revision per identity. |
| CompensationStatement, Component | Speaker, kind, original text, currency, period, decimal bounds, conditions, component type and amendment reference. Preserve competing statements. |
| Proposal, Decision, Effect, Dependency, Correction, Review | Input versions, evidence, alternatives, disposition, reason, actor, decision time, before/after changes and dependency edges. One open review per issue key. Scope corrections to specific assertions. |
| Job, CommandReceipt, Outbox | Work key, generation, attempt, lease token/expiry, due time and state. Unique owner, command type and idempotency key with request digest. Index runnable work by class and due time. |
| Reminder, Notice, Subscription, Dispatch | Target revision and offset, logical recipient key, read/superseded state, protected device endpoint and keys, attempts and provider result. Unique notice per owner and occurrence, dispatch per notice and subscription with attempt history. |
| Suppression, ErasureRun | Optional narrowly scoped keyed fingerprints, policy expiry, deletion phase and cleanup checkpoints. Never keep deleted text in suppression rows. |

Store known instants as UTC timestamps alongside original zone/offset and wording. Use separate local date/time and precision fields for incomplete values. Enforce valid combinations with checks. Keep source, decision, effective and future appointment times distinct. Unknown values stay nullable with an uncertainty reason. Index owner plus stage, normalized company/role, identifiers, thread, action status/due time and active schedule start. Use normalized columns for constraints and filtering, versioned JSON for bounded proposal details.

## 4. Gmail intake and recovery

### Authorization and controls

Provision private Kairo accounts administratively. Use Django sessions with secure HttpOnly cookies, CSRF checks and rate-limited login. Explain mailbox access before redirect. Use a server-side authorization code exchange with state bound to session and expiry, PKCE and a registered exact redirect. Request [Gmail read-only access](https://developers.google.com/workspace/gmail/api/auth/scopes) for message bodies. Bind a verified provider identity to the connection, documenting any additional identity scopes before consent. Keep Google tokens server-side, encrypted with a versioned key outside PostgreSQL. The adapter exposes reads and subscription management only.

| User or provider action | Result |
|---|---|
| Sign out | Invalidate session, remove local snapshot and detach this browser's push binding. Server sync continues. |
| Pause ingestion | Block new provider calls and renewals, preserve cursor and display stale status. Resume through reconciliation. |
| Pause automation | Authorized sync can persist pending references. Defer automatic domain changes and related alerts. Existing confirmed reminders remain eligible. Revalidate backlog on resume. |
| Revoke or disconnect | Stop access, invalidate generation, show reconnect state. On intentional disconnect relinquish watch/grant where available and remove credentials. Retain derived records. |
| Reconnect | Verify mailbox identity. Resume same mailbox from saved coverage. A different mailbox gets a new identity, consent and import with no inherited cursor. |

Check generation before provider calls and again before storing responses. Discard late responses after invalidation. Serialize token refresh per connection. Separate transient failures from revoked grants.

### Synchronization protocol

1. Establish a mailbox-wide [Gmail watch and Pub/Sub pull subscription](https://developers.google.com/workspace/gmail/api/guides/push). Restrict topic publishing to the authorized Gmail integration and pull permissions to the subscriber. Persist initial history anchor and expiry before listing. Renew daily with expiry monitoring. Renewal never jumps the committed cursor.
2. Freeze the selected import interval, provisionally the previous 30 days. Page through eligible messages including sent and archived mail. Exclude drafts, spam and trash automatically. Store each page's source references, pending jobs and checkpoint atomically. Restart an invalid page token by scanning the same interval. Show actual progress and gaps.
3. Drain history from the anchor to cover changes during import. For incremental sync read all history pages from the last committed cursor. Upsert changed sources, record unavailable evidence for removed messages and ignore label-only repeats without new facts. Advance the cursor to the completed history response only after all work is durable.
4. Treat a Pub/Sub notification as a wake-up. Map the mailbox hint through verified active connections, persist a dirty generation and acknowledge after commit. Coalesce repeated hints. If the generation changes during a run, schedule another pass. Run periodic catch-up even in silence, on restart and on user resync.
5. On [expired Gmail history](https://developers.google.com/workspace/gmail/api/guides/sync), capture a fresh anchor, fully rescan authorized coverage including gaps since last success, reconcile known source availability and drain changes again. A long outage can exceed the initial window. Show any irrecoverable gap or restricted interval explicitly. Never infer a recruitment outcome from a missing source.
6. Fetch message content only for authorized work. Normalize in bounded memory and discard unrelated content. A crash can refetch by ID. A missing message leaves an explicit unavailable disposition. Provide manual reprocessing by authorized message reference, still subject to ownership, suppression and validation.

Report discovery coverage, last successful sync, pending interpretation, reviews and failed work independently. A cursor can advance past a durable pending job. It cannot advance past an unrecorded source.

## 5. From message to proposal

**Normalize.** Limit MIME depth, decoded size and parser time. Separate new text, quotations, forwards, signatures and calendar parts. Preserve attribution and offsets into a versioned normalized representation. Parse safe textual calendar fields without remote references. Flag material unsupported attachments. Never load remote images, follow links, run attachments or give a model tools. Render excerpts as text and allow user-initiated, scheme-checked links.

**Discover.** Suppress only clear non-recruitment and bulk marketing. Route uncertain cases through classification. Separate personalized outreach from candidacy. Extract zero or more claims with speaker, negation, condition, round and evidence. A forwarded assertion can describe an earlier event.

**Retrieve.** Start with scoped verified identifiers, approved links, prior references and corrections. Expand through employer aliases, roles, contacts, dates and indexed PostgreSQL text search, including archived and terminal candidates. Test an initial budget of five candidates with up to three relevant events each, expanding once to ten candidates on conflict. Always check strong identifier conflicts and protected decisions outside the display limit. Abstain if truncation could hide a plausible match. Tune budgets on held-out candidate recall and context cost.

**Interpret.** Rules can produce complete proposals directly. For unresolved cases send only the necessary source spans and same-owner candidate summaries to a local structured-output adapter. Give it request-local aliases, no credentials, database access or external tools. Validate strictly, reject unknown operations and references, and verify quoted evidence against the actual source. Example proposal fragment for a new interview request follows.

```json
{
  "schema": 1,
  "intent": "record_event",
  "event": "interview_requested",
  "target": "candidate_2",
  "alternatives": [],
  "conflicts": [],
  "evidence": [{"source": "message_1", "span": "s3", "speaker": "recruiter"}],
  "effective": {"precision": "unknown", "value": null},
  "reason": "The recruiter asks the candidate to provide interview availability."
}
```

The host binds owner, source revision and candidate versions. A request for availability may support Interview and a reply action, with no confirmed appointment. Model certainty never authorizes a change.

**Benchmark before expanding.** Compare rules only, rules plus lexical retrieval and local inference, then optional hybrid retrieval on identical labeled cases. Measure top-k recall, wrong associations, review load, inference calls, latency and memory. Add embeddings only for demonstrated gains with owner-scoped indexing, deletion and reindex plans. Start one inference at a time on Senyu. Compare quantized local models and CPU fallback with measured GPU availability. Pin the selected artifact digest, prompt, schema, rules and retrieval settings. No cloud fallback.

## 6. Decision transaction and replay

Use the same command path for rule output, AI proposals, review resolutions and manual changes. Manual assertions supply their own evidence. Shadow executions store evaluation results only, with no business effects, user reviews or alerts.

1. Verify owner, processing permissions, generation and suppression. Validate operation schema and types. Verify attributable evidence, scope and conditionality.
2. Resolve identity and duplicates. Respect approved links and corroborated candidate-specific IDs. Treat requisitions, domains, names, similarity and threads as supporting signals. Conflicting identifiers or competing plausible candidates require review. Only affirmative new candidacy permits creation after a fresh duplicate check.
3. Evaluate chronology, manual protections, lifecycle and consequences using [BL-03 through BL-12](BUSINESS_LOGIC.md). Require stronger evidence for terminal outcomes, reopening, schedule replacement or cancellation and conflicting terms. Group dependent claims. Independent groups may proceed separately.
4. In a short database transaction lock the owner's decision-state row, then affected records in stable ID order. All writers including manual edits and deletion use this ordering. Check command receipt, re-read versions, permissions, candidate set and corrections, then rerun relevant guards. If context changed materially, release and recompute. Never wait on inference or network inside a lock.
5. Commit effects, evidence links, decision, dependencies, current projections, invalidated reminders, notification intents and command receipt together. On failure roll back the group. Retry with the same key. Owner serialization covers races where no application exists yet.
6. Return a disposition of accepted, duplicate, irrelevant, deferred, invalid, retryable or suppressed. Persist concise reasons. Malformed provider output is a technical failure with bounded retry. Material uncertainty becomes a grouped review. Duplicate and ignored claims produce no alerts.

| Identity layer | Replay rule |
|---|---|
| Provider source | Mailbox and message ID survive redelivery and label changes. A fresh attempt has its own ID. |
| Assertion | Link stable source revision, evidence span and claim scope to prior decisions. Changed interpretations enter correction checks. |
| Business occurrence | Resolve process, event type, round, appointment or obligation, explicit references and effective context. Attach corroboration to the existing occurrence. Ambiguous repeats go to review. Never collapse by date or text alone. |
| Effect | Use a unique decision and effect key. Repeating an HTTP key with a different payload fails. Revalidate delayed work against current versions. |
| Alert | Unique recipient, occurrence or reminder revision and offset, and category. A provider retry reuses the logical notice. |

### Projection rules

- **Process.** Maintain separate opportunity states New, Interested, In Discussion, Converted, Declined and Closed. Conversion links one confirmed candidacy and preserves provenance. Split distinguishable roles. A later attempt at the same vacancy can be distinct.
- **Stage.** Implement BL-07 as explicit transition guards over Applied, Acknowledged, Shortlisted, Assessment, Interview, HR Discussion, Negotiation, Offer Received, Hired, Rejected, Withdrawn and Closed. Preserve parallel activity and repeated rounds. Use effective chronology, then attributable source timing and explicit supersession. Unresolved material ties require review. Display ordering alone has no authority. Offer acceptance alone cannot establish Hired.
- **Terminal outcomes.** Cancel obsolete actions and reminders, preserve explicit continuing obligations and past activity, and hold ambiguous commitments for review. Reopening requires explicit same-process continuation and renews only supported obligations. Hired reversals require correction or exceptional review.
- **Appointments.** Group tentative alternatives. Identify continuity by calendar UID/instance, references and process context. Supersede only an identified revision. Preserve cancellation and completion history. Elapsed time cannot establish attendance. Flag ambiguous zones and daylight-saving conflicts. Convert known instants for display only.
- **Obligations.** Distinguish requester, deliverable, process, round and renewal. Support outstanding, completed, dismissed and canceled. Derive overdue from an elapsed known deadline or after a date in its supported zone. No guessed midnight or reminders for imprecise dates. Sent evidence may fulfill the specific requested reply. Dismissals survive equivalent replay.
- **Terms.** Separate expectations, budgets, offers, counteroffers and agreements. Supersede only matching scope. Preserve ranges and components without computed totals or conversions.

### Review and reversal

Show evidence, uncertainty, alternatives and a preview of affected records. Revalidate open reviews on approve, edit, reject, reassign or dismiss. Supersede stale issues. A scoped correction protects equivalent evidence while genuinely new facts can advance the process.

For merge, preview both histories, require user selection of survivor and conflict resolution, coalesce only true duplicates and redirect valid links. For split/unlink, move selected support and dependent effects, recompute both sides and retain explicit distinctness. For undo, walk dependency edges, compensate still-attributable effects, preserve independent later events and review conflicting descendants. Never cascade-delete a creation that now supports other facts. Mark obsolete notices superseded. Recompute affected statistics on the next read.

**Worked example.** Two applications share an employer. A new thread carries a verified application ID and a round-two invitation. The worker links the correct attempt and commits an Interview event, appointment revision A and reminder intents. A reschedule creates B and invalidates A. Replaying the invitation adds no appointment. A later rejection naming only the employer opens one review. Neither stage changes. A worker holding an old proposal must re-read any user correction before applying it.

## 7. Jobs and notification delivery

Separate sync, interpretation, reminder/dispatch and maintenance worker pools. Claim due rows with `FOR UPDATE SKIP LOCKED`, issue expiring lease tokens and commit before work. Heartbeat long tasks. Acknowledge only with the current token and generation. Reclaim expired leases. Use bounded exponential backoff with jitter, respect provider retry hints and park exhausted work with a visible reason and retry command. A scheduler inserts unique time-bucket jobs for watch renewal, catch-up, due reminders, retention and lease recovery.

Prioritize current changes and reminders over backfill. Limit per-owner batches and queued inference. When saturated, pause import paging at durable checkpoints, retain incremental references and expose age. Keep capacity for web requests and operational jobs. Measure starvation and drain time after recovery.

1. Consume committed intents idempotently. Create durable in-app notices for significant developments and due reminders. Routine acknowledgments appear in activity. Apply BL-14 category defaults to advancements, outcomes, schedule changes, urgent reviews and connection failures.
2. Schedule configurable offsets from confirmed instants. Proposed interview defaults are 24 h and 1 h, assessment/action defaults 24 h and 2 h. Within missed windows produce at most one useful current alert. Historical imports and old outcomes stay quiet. Future valid reminders remain eligible.
3. Before dispatch recheck owner, stage, status, revision, time, preferences, quiet hours, subscription and deletion. Defer nonurgent alerts during configured quiet hours, drop stale ones and require opt-in for urgent bypass. A current urgent recovery event can generate one accurately timed notice.
4. Ask permission through a user gesture. Use [Web Push and a service worker](https://developer.mozilla.org/en-US/docs/Web/API/Push_API) with VAPID, protected subscription endpoints, generic text and an opaque notice route. Restrict outbound destinations to approved push services. A click authenticates, verifies ownership and resolves the current target or shows unavailable.
5. Track attempts, provider acceptance, observable delivery and read state separately. Retire expired endpoints, retry transient failures and preserve in-app history. Reuse a stable notification tag to reduce visible duplicates after uncertain sends. A crash after provider acceptance can repeat transport. No guarantee of device delivery or recall.

## 8. HTTP and client contracts

Serve JSON under `/api/v1` on the PWA origin. Require session and CSRF protection on mutations, validate OAuth callback state, paginate timelines by stable cursors and use explicit allowlists for filters. Commands accept an idempotency key and expected resource version where applicable. Return 202 and a scoped job URL for long work, 409 for stale versions with refresh instructions, 422 for semantic errors and 404 for missing or foreign records. Never expose provider secrets or internal prompts.

| Routes relative to API root | Contract |
|---|---|
| `POST /session`, `DELETE /session`, `GET/PATCH /settings` | Authentication, time zone, privacy, automation, devices and reminder preferences |
| `POST /mailbox/connect`, `GET /mailbox/callback`, `GET /mailbox` | Consent redirect, verified connection, coverage, health and backlog |
| `POST /mailbox/{command}`, `GET /jobs/{id}` | Allowlisted import, pause, resume, disconnect, resync and reprocess commands with progress |
| `GET /home`, `GET /stats`, `GET /snapshot` | Priorities, cohort and activity filters, health and minimized offline data |
| `GET/POST /processes`, `GET/PATCH/DELETE /processes/{id}` | Filter by kind, company, role, stage and archive. Manual assertions, archive or confirmed deletion |
| `GET /processes/{id}/timeline`, `GET /evidence/{id}` | Events, terms, source availability, permitted excerpts and decision attribution |
| `POST /changes/preview`, `POST /changes/commit` | Link, unlink, merge, split, convert, correct or undo. Bind preview to owner, operation digest and versions. Recheck on commit. |
| `GET/POST /actions`, `GET/POST /schedules`, `PATCH /actions/{id}`, `PATCH /schedules/{id}` | Create or revise obligations and appointments with history |
| `GET /reviews`, `POST /reviews/{id}/resolve` | Grouped open issues and validated resolutions |
| `GET /notices`, `PATCH /notices/{id}`, `POST /subscriptions`, `DELETE /subscriptions/{id}` | History, read/dismiss and device controls |
| `POST /exports`, `GET /exports/{id}`, `DELETE /account` | Reauthenticated private download and confirmed erasure with cleanup tracking |

**Views.** Prioritize overdue/outstanding tasks, confirmed upcoming interviews, urgent reviews and recent changes. Separate tentative, undated and unknown information. Show mobile pipeline, desktop Kanban, history, evidence and correction controls. Provide keyboard alternatives to drag, visible focus, accessible names, touch targets, readable contrast and screen-reader announcements. Target WCAG 2.2 AA on core routes. Test current Android Chrome and desktop Chrome/Edge provisionally.

**Statistics.** Query distinct surviving applications including archived and terminal records by default. Exclude converted opportunities and merged duplicates from opportunity counts, and all opportunities from application counts. Stage totals reconcile to the selected application cohort. Count active and terminal states separately. Count confirmed future interview appointments and outstanding tasks independently. Count applications ever issued a valid offer once, separately from current Offer Received. Show terminal rate denominators and undefined zero denominators. Separate known start-date cohorts from event-time activity. Show unknown dates and active filters.

**Offline.** Cache versioned static assets only in Cache Storage. Mark private API responses no-store. Write an explicit owner/session-partitioned IndexedDB snapshot of minimal process summaries, upcoming schedules, pending actions, snapshot time and last sync. Exclude bodies, links, compensation, credentials and attachments. Display stale status during network/server failure, disable mutations and never queue edits. On sign-out or switch clear memory, snapshots, browser notices and push bindings across tabs before exposing another account. Offline sign-out locks locally and requires server session reconciliation before reuse. Remote revocation cannot erase unreachable devices. Explain this on shared devices.

## 9. Privacy, erasure and recovery

| Data | Proposed handling pending D-05 |
|---|---|
| Raw mail, parser buffers, inference context | In memory for the attempt. Disable prompt/body logging and persistent raw caches. Refetch if authorized and needed. |
| Relevant excerpts, facts, audit, reviews | Retain minimum supporting content for the approved record lifetime. Purge superseded payloads under policy. Mark lost evidence unavailable. |
| Unrelated sources, technical attempts, logs | Discard content immediately. Keep only necessary replay metadata and bounded redacted diagnostics. |
| Tokens, device secrets, exports | Encrypt at rest, restrict key access and rotate by version. Expire protected export artifacts and remove bindings on disconnect or deletion as applicable. |
| Suppression, backup and erasure metadata | Approve purpose, identifiers, retention windows and expiry before live data. Keep restore exclusions independently of the database being restored. |

Export a versioned JSON bundle of owned applications, opportunities, timelines, schedules, actions, decisions and available evidence references. Exclude unrelated mail and secrets. Recheck owner and expiry on download.

For record deletion preview affected evidence and rediscovery behavior. Delete derived copies, indexes, audit payloads, exports and orphaned references. Redact shared excerpts down to necessary surviving support. If authorized, keep keyed owner-specific fingerprints of the exact source claim or attempt. Never suppress an entire employer or message containing other independent claims. Full erasure removes suppression too. Explain that fresh imports can rediscover Gmail data.

For account erasure, first freeze the owner and invalidate sessions, worker generations and delivery. Durably record an opaque restore exclusion in a separately protected store before acknowledging deletion. Retry cleanup until credentials, subscriptions, queued work, personal records and reachable caches are removed. Keep exclusion markers only through the lifetime of affected backups. This operational marker is separate from recruitment suppression. Apply equivalent scoped exclusions to post-backup record deletions. Reject restore activation if exclusion history is unavailable. Never modify Gmail content.

## 10. Senyu operations

- **Topology.** Ubuntu Server 26.04.1 LTS, i5-12400F, 32 GB RAM, RX 7600 with 8 GB VRAM. Run Caddy, API, subscriber, scheduler, workers and PostgreSQL in Compose with a persistent database volume. Reach host Ollama over a restricted private interface. Keep database, inference and admin ports private. Start with one inference worker, benchmark CPU and GPU separately, then set memory, CPU, disk and connection limits from observed peaks.
- **Reachability.** Serve Kairo over HTTPS only on the trusted LAN. Use separate Compose projects, databases, volumes, secrets and origins for development and deployment on Senyu. Keep development ports on loopback by default. Restrict Caddy ingress to the LAN and verify IPv4 and IPv6 reachability. No public ingress or remote access setup. Choose a hostname and certificate trusted by Android and desktop and verify Google redirect compatibility before consent. Gmail, Pub/Sub pull and Web Push still require outbound Internet access. Away from the LAN a device may receive an alert but opening live details requires reconnecting. Show stale or unavailable status until then.
- **Protection.** Restrict trusted hosts/origins, use CSP, secure headers, sanitized rendering, encrypted host storage and protected secret mounts outside Git. Separate Google, database, signing and backup keys. Limit worker egress by role. Test session fixation, CSRF, malicious links, subscriber spoofing and foreign object access. Review [Google restricted scope requirements](https://developers.google.com/identity/protocols/oauth2/production-readiness/restricted-scope-verification) before live use and again before any distribution change.
- **Observability.** Expose private liveness and readiness endpoints. Track watch expiry, coverage lag, oldest pending job by class, retries, parked work, inference calls and duration, abstentions, dispatch results, p95 reads, event delay, saturation, free disk and last verified backup. Use opaque correlation IDs without subjects, addresses, bodies, tokens, endpoints or high-cardinality owner labels. Surface reconnect, stalled imports and pending work in the UI. Alert the operator on expiring watches, growing queues, failed backups and exhausted storage.
- **Deployment.** Pin dependencies, image digests and model versions. CI checks migrations against an empty and prior schema. Back up, apply additive migrations once, deploy compatible web and worker images, verify health and run a synthetic workflow. Drain old jobs before removing fields. Roll back compatible images or disable a failing automation category. Use tested restoration for incompatible data changes.
- **Recovery.** Propose daily encrypted off-host PostgreSQL backups plus configuration, deployment manifest and separately recoverable keys. Monitor actual backup age against proposed RPO of 24 hours. Restore into isolated containers with workers and outbound calls disabled. Validate checksums, schema and key access, apply erasures and expired retention, invalidate old sessions, then verify owner isolation, counts, corrections, cursors, pending work and notification history. Reconcile post-backup changes with the owner where manual decisions or dispatch receipts could have been lost. Resume sync in quiet mode, renew watches, revalidate reminders and suppress uncertain duplicate sends before enabling normal operation. Record measured loss and time to usable service against proposed RTO of four hours. Gmail replay cannot recover lost manual edits.

## 11. Verification strategy

Use manual walkthroughs as the primary verification method. Record short expected and observed results against the roadmap IDs. Prioritize small repeatable checks for isolation, replay and unsafe transitions. Use synthetic inputs, real database roles and physical Android checks as the relevant features land. Exercise crashes before and after each durable boundary. Vary event order, repeated delivery and worker concurrency. Compare normalized final projections and logical effect counts. Freeze model and rule versions for each held-out run. The [roadmap](ROADMAP.md) assigns test scenarios, release gates and operational evidence to delivery phases.
