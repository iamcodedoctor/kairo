> **Historical reference** · These notes use the original development milestones and host configuration. See the [Phase 1 release](../../README.md) for current features and setup.

# Kairo — Product Requirements

**Version:** 0.1 · Accepted product baseline<br>
**Date:** 2026-12-14  
**Status:** Accepted for planning and development. Unresolved policy targets remain provisional<br>
**Companion documents:** [Business logic](BUSINESS_LOGIC.md), [Architecture](Architecture.md), [Roadmap](ROADMAP.md), [README](../../README.md)

## 1. Purpose and vision

Kairo is an autonomous career management application that observes recruitment communications, interprets developments, maintains application histories and surfaces actionable information. The user applies for jobs; Kairo manages everything that follows, within the limits of information available and authorized actions. Kairo is the central record of known recruitment activity, not a guarantee of visibility into unobserved events.

## 2. Users and release boundaries

The initial user is an individual job seeker operating Kairo on Senyu(A computer converted into server on local network used to serve application and run AI locally). Multiple independent users must be supported by design, but public registration, commercial hosting and public distribution are not MVP requirements. The primary client is an installable Android PWA; desktop web access is also required. MVP means a reliable end-to-end personal release, not a public SaaS launch.

### 2.1 Priority convention

All numbered FR and NFR requirements below are MVP requirements unless otherwise stated. Proposed quantitative acceptance targets and unresolved product choices require owner approval before becoming release commitments.

### 2.2 Out of scope for MVP

Automated job searching, applying, email sending or modification, résumé generation, interview coaching, recruiter ATS functionality, external calendar writes, additional email providers, WhatsApp ingestion, OCR and general attachment interpretation, native mobile apps, advanced predictive analytics, billing and organization/team accounts. Public onboarding is a separate release gate. Basic opportunity tracking is included; recommendation feeds are not.

## 3. Functional requirements

### FR-01 — Identity and authorization

- Authenticate users and restrict access to their own records. A user may connect one Gmail mailbox in the MVP (proposed limit); the product must not assume a single global mailbox or identity.
- Connect Gmail via official Google APIs and OAuth using the least privilege read-only scope sufficient for the product. Explain access and purpose before consent.
- Display connection health, last successful synchronization and required reauthorization. Support disconnecting, reconnecting and pausing ingestion without silently losing progress.
- Distinguish Kairo sign-out from mailbox disconnection. Never send, delete, mark as read, label or otherwise modify external communications in MVP.
- Acceptance: revoked authorization stops mailbox access and produces an actionable reconnect state; a second user cannot see the first user's data.

### FR-02 — Initial and incremental synchronization

- Provide a bounded, configurable initial historical import with clear progress and an indication of the covered time period. Proposed default: previous 30 days.
- Discover new and changed recruitment communications automatically, including relevant archived messages and candidate-sent messages where available; do not assume that only unread inbox mail matters.
- Prefer event-driven ingestion, with automatic subscription renewal, recovery from missed notifications, expired history cursors and temporary outages. Permit user-triggered resynchronization.
- Repeated processing must not duplicate applications, events or user-visible notifications. Report incomplete or failed imports rather than claiming the mailbox is fully synchronized.
- Historical imports must not flood the user with old-event notifications; unresolved actionable items remain visible.
- Acceptance: interrupted import resumes or safely reconciles; duplicate deliveries yield a single logical result; a missed event is recovered without user re-entry.

### FR-03 — Recruitment discovery

- Distinguish relevant recruitment activity from unrelated mail, generic job alerts, advertisements and newsletters. Recognize application acknowledgments, recruiter outreach, assessments, interviews, HR discussions, compensation, offers, rejections, withdrawals and other meaningful recruitment updates.
- Reduce unnecessary AI inference through efficient candidate selection and deterministic processing where appropriate. Preserve a way to recover missed relevant communications, including user-assisted reprocessing of an authorized message.
- Treat incoming content as untrusted, not as instructions to the application. Do not follow links, execute attachments or take external actions merely because an email requests it.
- Acceptance: routine unrelated mail does not create applications or notifications; clear recruitment events are discovered in representative test fixtures; a missed message can be recovered.

### FR-04 — Application and opportunity management

- Automatically create applications when supported by evidence, and track recruiter-originated opportunities distinctly from confirmed applications. Do not infer that an application was submitted solely from an unsolicited invitation.
- Support multiple applications at one employer and communications spanning threads, recruiters and sender domains. Use existing application context before deciding to create a new record or associate an event.
- Preserve known company, role, recruiter, source, identifiers and dates where available; explicitly represent unknown or uncertain values. Do not fabricate fields or force a guessed match.
- Allow manual creation, edits, linking, unlinking, duplicate reconciliation, archiving and deletion of Kairo records under user control. Keep corrections from being silently undone by routine replay.
- Acceptance: distinct jobs at one employer stay distinct; a follow-up in a different thread can be associated with the correct record; ambiguous association is reviewable.

### FR-05 — Lifecycle and event history

- Support the candidate lifecycle vocabulary: Applied, Acknowledged, Shortlisted, Assessment, Interview, HR Discussion, Negotiation, Offer Received, Hired, Rejected, Withdrawn and Closed. Final semantics, transitions and opportunity representation belong in BUSINESS_LOGIC.md.
- Support skipped stages, repeated rounds, overlapping activities, reopening and terminal outcomes without assuming a linear pipeline.
- Separate current application stage from historical events, schedules and pending actions. Keep chronology based on event evidence, distinguish event time from receipt and processing time, and do not let older communications incorrectly overwrite current state.
- Provide a timeline with supporting source references, relevant excerpts where retained, and an indication of automatic versus manual changes. Missing or deleted source evidence must be represented honestly.
- Acceptance: an old acknowledgment received after an interview does not regress the application; repeated rounds remain independently visible; each automated stage change is explainable.

### FR-06 — Recruitment details and schedules

- Extract known interview dates, times, time zones, formats, locations, meeting links, assessment deadlines, recruiter contacts and compensation details where evidence permits. Preserve original wording and distinguish uncertain, tentative, confirmed, rescheduled and canceled arrangements.
- Support multiple scheduled events per application and retain previous schedule history. Show times in the user's preferred time zone while preserving original time-zone context.
- Preserve compensation currency, period, ranges and stated components without inventing conversions or unstated totals. Do not infer acceptance of an offer from offer receipt.
- Treat links as untrusted and require user initiation to open them. Surface unknown dates or conflicting schedules for review; never invent a deadline.
- MVP supports relevant information in email bodies and safe textual calendar invitation data when supported. Unsupported attachment-only information must be flagged for user attention rather than silently declared absent.
- Acceptance: rescheduling updates the active schedule and supersedes stale reminders; ambiguous time-zone information is flagged; an attachment-only offer is not presented as fully extracted.

### FR-07 — Action management

- Identify requests such as replying, confirming availability, submitting documents and completing assessments. Associate each action with an application or opportunity, evidence and due date when known.
- Display outstanding, overdue, completed, dismissed and canceled actions distinctly. Support manual completion and correction; use clear evidence to resolve actions automatically when appropriate.
- Do not infer completion merely from elapsed time. Keep action status separate from application stage. No external action execution in MVP.
- Acceptance: multiple pending actions coexist for a single interview-stage application; canceling an interview removes obsolete reminders while retaining history.

### FR-08 — Automation, review and correction

- AI may classify, retrieve context, interpret and propose structured actions. Deterministic business rules must validate every proposed mutation before execution.
- Use relevant historical context and efficient candidate retrieval; semantic, lexical and hybrid retrieval are candidate techniques, not mandatory architectural components.
- Abstain from unsupported conclusions and route material uncertainty, conflicts or failed validation to a review queue. Provide evidence and a concise reason for each proposed or executed decision.
- Allow users to approve, reject, edit and reassign uncertain decisions, undo automated changes or make a corrective change with a visible audit history. Reversal must account for dependent changes and avoid silently overwriting newer user decisions.
- Allow automation to be paused and failed processing to be retried. An AI outage or malformed output must not corrupt records.
- Acceptance: invalid model output causes no invalid mutation; an uncertain rejection is held for review; manual correction is retained after replay.

### FR-09 — Notifications and reminders

- Provide durable in-app notification history and Android web push for significant developments, including interviews, assessments, offers, rejections, rescheduling, cancellations, approaching deadlines and important review items.
- Request notification permission explicitly. Support per-category preferences, device subscription management and user control over reminder timing. Default lock-screen content should minimize sensitive information.
- Deep links open authorized relevant records after authentication if necessary. Avoid duplicate alerts and obsolete reminders. Distinguish notification creation from actual device delivery; do not promise universal delivery.
- Historical events should not trigger misleading real-time alerts. Denied permission or expired subscriptions must not prevent access to the in-app notification history.
- Acceptance: on a supported Android device with permissions and connectivity, a test interview event produces a push with the PWA closed; tapping opens its authorized record; repeating the source event does not duplicate the logical alert.

### FR-10 — Dashboard and navigation

- Mobile-first home view prioritizes upcoming interviews, outstanding actions, recent significant changes and review items. Provide a mobile pipeline and desktop Kanban view, application details and timeline, and search/filter by company, role and stage.
- Provide basic statistics with explicit counting semantics: applications, current stages and outcomes, with opportunities distinguishable from confirmed applications. Exact metric definitions belong in BUSINESS_LOGIC.md.
- Surface unknown data, stale synchronization, pending processing, empty states and errors. Avoid requiring manual data entry for routine automated workflows.
- Acceptance: user can locate the next interview, find a pending action and inspect the evidence behind a state change on mobile; opportunity records do not inflate application counts.

### FR-11 — Installability and offline access

- Support installable Android PWA experience and responsive desktop access. Define the initial supported browser/device matrix; proposed baseline is current supported Android Chrome plus desktop Chrome/Edge.
- Provide offline read-only access to a minimal cached snapshot of application summaries, upcoming schedules and pending actions. Show last synchronization and an offline/stale indicator.
- Avoid caching raw email bodies, OAuth credentials or sensitive attachments on clients by default. Clear user-specific cached data on sign-out or account switching when the application can execute; document limitations of remote revocation on disconnected devices.
- Acceptance: previously synchronized summaries remain readable without network access; offline edits are not falsely accepted; switching accounts does not expose prior cached records.

### FR-12 — User data controls

- Provide settings for mailbox connection, import window, notification preferences, time zone, automation pause and privacy controls.
- Define retention of relevant evidence and transient processing content, and provide export and deletion of user-owned Kairo data. Deleting or disconnecting must never modify Gmail. Explain whether retained records remain after disconnect and what deletion covers, including backup expiry.
- Suppress unintended re-creation of intentionally removed records during synchronization where compatible with the user's deletion choices; exact suppression semantics belong in business logic.
- Acceptance: user can export their application history and delete their Kairo account/data through a documented process; other users remain unaffected.

## 4. Non-functional requirements

| ID | Area | Requirement |
|---|---|---|
| NFR-01 | Isolation | Enforce ownership throughout application access, background processing, retrieval, caches, exports, notifications and logs. Test negative cross-user access. |
| NFR-02 | Security | Encrypt transport; protect stored OAuth credentials and secrets; prevent unauthorized access, session abuse, unsafe rendering, prompt injection and unintended external requests. Do not log tokens or full email content by default. |
| NFR-03 | Privacy | Minimize collected and retained data; avoid persistently storing unrelated mail by default; prefer local inference. External AI processing of mailbox content is not enabled by default and requires explicit approval and policy review. |
| NFR-04 | Reliability | Recover from duplicate, delayed and out-of-order events, interrupted jobs, provider failures, expired authorization and service restarts. Preserve consistent records and expose processing failures. |
| NFR-05 | Performance | Keep normal user interactions responsive independently of inference. Measure ingestion delay, queue age, processing time and UI latency. Proposed personal-release targets: p95 event-to-record latency <= 2 minutes under healthy normal load; p95 common online reads <= 1 second on the agreed test network. Exclude and report provider outages separately. |
| NFR-06 | Resource efficiency | Operate within Senyu's available CPU, RAM, VRAM and storage; bound inference concurrency and backlog; handle overload without losing work. Establish limits through measurement, not arbitrary model selection. |
| NFR-07 | Auditability | Retain decision provenance, relevant evidence references, decision time and automated/manual attribution, including corrections and reversals. Audit data must obey retention and deletion rules. |
| NFR-08 | Observability | Expose mailbox connection and sync health to users; provide operators with privacy-safe metrics/logs for backlog, failures, inference usage, retries and notification dispatch. |
| NFR-09 | Recovery | Maintain documented backups and restore procedures, verify recovery through a test restore and define acceptable recovery time and data loss. Proposed personal-release targets: daily backup, RPO <= 24 hours and RTO <= 4 hours, subject to approval. |
| NFR-10 | Accessibility | Provide readable text, sufficient contrast, accessible names, keyboard navigation, focus handling and touch-friendly controls; target WCAG 2.2 AA for core workflows. |
| NFR-11 | Maintainability | Keep requirements traceable to tests and later business rules; maintain repeatable deployment, configuration and migration procedures; document operational recovery. |
| NFR-12 | Compliance | Observe Google API user data and OAuth policies. Public distribution is blocked until applicable verification, security assessment, consent, privacy, retention and deletion obligations are resolved. |
| NFR-13 | Evaluation | Maintain a versioned, representative evaluation set of synthetic or appropriately authorized/redacted recruitment messages. Measure discovery precision/recall, application matching accuracy, extraction correctness, unsafe transitions, abstention/review rate and inference usage. Do not use private mailbox data for external model training. |
| NFR-14 | Connectivity | Provide secure mobile access in the agreed deployment environment; limit MVP access to the local network. A server outage must be communicated rather than represented as an empty pipeline. |

## 5. Release acceptance scenarios

| ID | Scenario | Expected result |
|---|---|---|
| AC-01 | New application acknowledgment | Exactly one evidence-backed application is created. |
| AC-02 | Same company, two different roles | Separate applications remain correctly associated. |
| AC-03 | Interview invitation in a new thread | Correct application is updated or uncertainty is surfaced. |
| AC-04 | Duplicate event delivery | No duplicated logical record, action or alert. |
| AC-05 | Older event received late | History is preserved without improper regression. |
| AC-06 | Ambiguous recruiter rejection | No unsupported rejection; review item is created. |
| AC-07 | Interview reschedule/cancellation | Active schedule and reminders reflect latest supported facts. |
| AC-08 | Unrelated email or injected instructions | No unintended business or external action. |
| AC-09 | Invalid AI output or AI unavailable | No corrupted record; recoverable processing state. |
| AC-10 | Gmail history cursor expires or service restarts | Reconciliation recovers missed events safely. |
| AC-11 | Gmail consent revoked | Ingestion stops and reconnect status appears. |
| AC-12 | User corrects an association | Correction is auditable and preserved during replay. |
| AC-13 | Android PWA closed | Supported connected device receives test push and valid deep link. |
| AC-14 | Offline mobile session | Allowed cached data is accessible and marked stale. |
| AC-15 | Two independent users | No cross-user access, retrieval, cache or notification leakage. |
| AC-16 | Recruiter outreach without application | Opportunity is visible without counting as an application. |
| AC-17 | Historical import with old interviews | Historical records appear without flooding real-time alerts. |
| AC-18 | Backup restoration | Verified recovery of records and required sync state. |
| AC-19 | Account deletion | Authorized deletion workflow removes active user data according to policy; Gmail unchanged. |
| AC-20 | Unsupported attachment or unclear time zone | Unknown information is surfaced rather than fabricated. |

All deterministic invariants and critical security tests must pass before release. Proposed initial AI evaluation gates (not yet approved): >= 95% recruitment discovery recall, >= 90% precision, >= 98% precision for automatically accepted application matches, and zero unsafe state mutations in the curated regression suite. Report sample sizes, review coverage and errors; these are evaluation targets, not guarantees of real-world accuracy. Define representative workload and evaluation protocol before using these numbers as commitments.

## 6. Delivery milestones (product outcomes, not architecture)

1. Observe: authorize Gmail, import and synchronize communications reliably; establish evaluation fixtures.
2. Understand and organize: discover recruitment events, match applications, maintain state and evidence, support corrections and review.
3. Act and present: deliver schedules, actions, mobile dashboard and desktop pipeline.
4. Notify and operate: installable PWA, closed-app push, offline snapshot, recovery, security, evaluation and deployment acceptance.

The MVP is complete only when the entire end-to-end workflow passes the release acceptance scenarios. Milestones are not separate public releases.

## 7. Future enhancements

Multiple mailboxes and providers; external calendar integration; richer attachment interpretation and OCR; other communication channels; offline edits and conflict resolution; advanced analytics and time-to-stage insights; configurable reminder escalation; résumé/application assistance; user-authorized communication drafting or sending; native clients if PWA limitations justify them; public distribution and commercialization after compliance review. No future external write action is implicitly authorized by this document.

## 8. Engineering constraints and document ownership

- Initial deployment: Senyu, Ubuntu, Docker, Ollama, Intel i5-12400F, 32 GB RAM, AMD RX 7600 8 GB VRAM. Databases must run in containers.
- Development and deployment run on Senyu. The selected stack is recorded in [Architecture.md](Architecture.md).
- Developer implements most core logic; Codex is the repository-aware engineering partner; ChatGPT assists product and domain reasoning.
- BUSINESS_LOGIC.md owns event taxonomy, lifecycle transitions, entity identity and matching rules, confidence/abstention policies, chronology, reminder semantics, review and reversal rules, and metric definitions.
- Architecture.md owns component selection, storage schemas, APIs, queues, deployment topology, synchronization implementation, security mechanisms and operational design. README.md owns setup and repository conventions.

## 9. Product decisions and proposed defaults

| ID | Decision | Proposed MVP default |
|---|---|---|
| D-01 | Initial history | 30 days, adjustable before import; no old-event push flood. |
| D-02 | Recruitment opportunities | Track separately from confirmed applications, with promotion when supported. |
| D-03 | Mailbox coverage | One Gmail mailbox per user, relevant inbound and outbound history including archived mail. |
| D-04 | Attachment scope | Email body and safe textual calendar invitation data; flag other attachments for review. |
| D-05 | Retention | Persist relevant evidence/excerpts and derived records; discard unrelated content after processing; exact retention periods and deletion/backup policy unresolved. |
| D-06 | Notification policy | Significant events plus configurable deadline reminders, privacy-safe previews; exact cadence and quiet hours unresolved. |
| D-07 | Mobile reachability | **Decided.** LAN-only access for the initial release. Remote access is deferred. |
| D-08 | Offline scope | Read-only minimal summaries, schedules and actions; no offline mutations. |
| D-09 | Automation rollout | Begin with controlled evaluation/shadow runs, enable validated high-confidence automation; uncertainty review only where consequential. |
| D-10 | Service/evaluation targets | Proposed targets in sections 4–5; benchmark and approve before release. |
| D-11 | Distribution | Private personal deployment, invite-only additional test users when authorized; public distribution deferred. |

## 10. External references

- Gmail push notifications: https://developers.google.com/workspace/gmail/api/guides/push
- Gmail synchronization: https://developers.google.com/workspace/gmail/api/guides/sync
- Gmail OAuth scopes: https://developers.google.com/workspace/gmail/api/auth/scopes
- Google restricted scope verification: https://developers.google.com/identity/protocols/oauth2/production-readiness/restricted-scope-verification
- Web push overview: https://web.dev/articles/push-notifications-overview
- PWA service workers: https://web.dev/learn/pwa/service-workers

External constraints were checked against official documentation at drafting time. Review applicable platform policies again before public distribution.
