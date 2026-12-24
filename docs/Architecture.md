# How Kairo turns mail into applications

[Demo](../README.md#run-the-demo) · [Screenshots](TOUR.md) · [Test results](../PROGRESS.md)

A single job search can produce several threads. A single employer can have several roles. Kairo keeps **messages**, **events** and **applications** separate so correcting an association preserves the source and the rest of the timeline.

## Runtime

```mermaid
flowchart TD
    UI[React and TypeScript] --> API[Django REST API]
    API --> DB[(PostgreSQL)]
    Gmail[Gmail API] -->|Change hint| PubSub[Cloud Pub/Sub]
    PubSub --> Pull[Pull subscriber]
    Pull --> Jobs[Owner-scoped jobs]
    Timer[Scheduler] --> Jobs
    Jobs <--> DB
    Jobs --> Sync[Mailbox worker]
    Sync <-->|Read-only requests| Gmail
    Sync --> Parser[MIME and calendar parser]
    Parser --> Analysis[Interpretation worker]
    Analysis <-->|Local inference| Ollama[Ollama]
    Analysis --> Rules[Evidence and timeline rules]
    Rules --> DB
```

Django serves the API and runs background processes from the same codebase. PostgreSQL holds both application state and the job queue. Vite proxies browser API requests in development. The optional HTTPS stack uses Caddy instead.

## Follow one message through the code

| Step | Decision | Implementation |
| --- | --- | --- |
| Authorize | Scope the OAuth callback to the signed-in owner and store encrypted credentials. | [Views](../backend/kairo/mailbox/views.py) · [Google adapter](../backend/kairo/mailbox/google.py) |
| Discover | Establish a watch, import a bounded time window and checkpoint Gmail history. | [Sync](../backend/kairo/mailbox/sync.py) |
| Schedule | Claim work with a lease, retry recoverable failures and reject stale completions. | [Job services](../backend/kairo/work/services.py) · [Recovery](../backend/kairo/work/recovery.py) |
| Parse | Bound MIME size and depth, separate quoted material, skip unsupported parts and read selected calendar fields. | [Parser](../backend/kairo/mailbox/parsing.py) |
| Interpret | Compare subject and body, validate model evidence and retain source coordinates. | [Extraction](../backend/kairo/intelligence/extraction.py) · [Classifier](../backend/kairo/intelligence/shadow.py) |
| Match | Consider identity, thread, sender and prior context. Local retrieval can propose an association. | [Candidate matching](../backend/kairo/mailbox/shadow_links.py) · [Resolution](../backend/kairo/applications/timeline.py) |
| Record | Recheck owner, mailbox, revision and worker ticket before saving the event and derived state. | [Worker](../backend/kairo/mailbox/processing.py) · [Gmail tracker](../backend/kairo/applications/gmail.py) |
| Correct | Preview changes, check versions and recompute affected histories. | [Corrections](../backend/kairo/applications/corrections.py) · [Commitments](../backend/kairo/applications/commitments.py) |

## Design decisions

### Let the first visible email start a timeline

A short import window can miss the initial acknowledgment. A supported interview, assessment or application receipt can create a record without a prior email. A missing title stays blank. Later evidence from the same thread and recruiter can supply it if the identity is unambiguous.

If another role at the same employer is a plausible match, Kairo can ask for review. A model suggestion alone cannot authorize a merge. The [tracking regression suite](../backend/kairo/mailbox/test_tracking.py) covers both first-contact creation and protection against conflicting updates.

### Keep time and stage independent

An interview can move without a stage change. A task can expire while the application stays active. Calendar revisions use event identity and sequence to select the current appointment. Uncertain times remain visible for clarification. The system plans reminder times locally. External push delivery is outside Phase 1.

### Treat worker output as revocable

A worker can finish after a pause, reconnect or correction. Kairo checks job leases and source revisions before committing results. Owner-scoped transactions set a local PostgreSQL context for [row-level policies](../backend/kairo/accounts/scope.py). The development role and the separate HTTPS runtime role have different privileges.

### Keep the demo independent

The [demo command](../backend/kairo/applications/management/commands/timeline_demo.py) creates a disconnected mailbox and runs fixed examples through timeline logic. It does not test Gmail consent or model performance. The [classifier benchmark](evaluations/MAILBOX.md) measures a separate part of the pipeline.

## Boundaries

English wording, unfamiliar templates, multiple roles in one message, attachment-only details and recurring calendars can lead to missed or uncertain results. The main Gmail workflow stores derived fields and source references. Any saved employer, role, recruiter, date and compensation information is still personal data. The [Gmail guide](GMAIL.md) covers access, local storage and pausing.
