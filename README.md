# Kairo

**The user applies for jobs. Kairo manages everything that follows.**

Kairo is a self-hosted, AI-powered career management application that automatically discovers, understands and organizes recruitment communications into an actionable view of a user's job search.

Rather than requiring users to manually maintain an application tracker, Kairo observes recruitment activity, associates communications with the correct applications, maintains evidence-backed histories and surfaces important developments, deadlines and decisions.

## Project status

**Phase 5 is in development.** Phases 3 and 4 have passed synthetic and manual checks. The [history dashboard](docs/DEVELOPMENT.md#synthetic-history-replay) compares six ways to link follow-ups to seeded applications. The [live Gmail test](PROGRESS.md) verified 100 synthetic messages and Pub/Sub acknowledgments. Recovery checks and live automation qualification remain open.

Kairo is Project 001 in a practical software engineering initiative focused on building, deploying and operating production-quality applications. Its initial release is intended for personal use on **Senyu**, a self-hosted Ubuntu server, with multi-user isolation designed in from the beginning.

The product requirements have been accepted by the project owner; the domain specification has been prepared for architecture planning. The features described below represent intended scope, not implemented functionality.

## AI evaluation and model choice

**Qwen3 8B with prompt v2 and two rules is the development baseline.** The team used 150 synthetic emails to compare models, 75 to select a configuration and 75 for a final check. The selected configuration matched 63 of 75 test labels with a verifiable quote (84%). Median inference took 0.88 seconds on Senyu. Two messages covering multiple roles were reduced to a single offer. Automatic tracking is off by default.

See [how we evaluated and chose the baseline](docs/evaluations/README.md), [the dashboard and reproduction steps](docs/evaluations/MAILBOX.md) and [saved scores, prompts and confusion matrices](docs/evaluations/mailbox-v1.json). Reading these files requires no inference.

## Application tracker

[Desktop preview](docs/images/overview.png) · [Mobile preview](docs/images/overview-mobile.png) · [Launch instructions](docs/DEVELOPMENT.md#application-tracker)

The Phase 3 tracker supports manual application entry, notes, stage changes, edit history, review, archive and restore. In development, the owner of the synthetic benchmark can explore the 300 messages separately from personal applications. A preview corresponds to one message. The separate [timeline demo](docs/DEVELOPMENT.md#phase-3-timeline-demo) matches synthetic messages across threads, tracks opportunities, and supports review, split, merge and undo. [Automatic Gmail tracking](docs/DEVELOPMENT.md#automatic-gmail-tracking) can create cards from supported acknowledgments and apply verified follow-ups to existing histories. Uncertain associations go to Review.

The [Phase 4 commitments demo](docs/DEVELOPMENT.md#phase-4-commitments-demo) adds interview revisions, task deadlines, compensation history and reminder planning. Open a saved application to add or edit these manually.

## Core capabilities

- **Recruitment discovery:** Automatically identify relevant Gmail communications through official Google APIs and OAuth.
- **Application management:** Discover applications and recruiter opportunities, associate related communications across threads and distinguish multiple positions at the same company.
- **Contextual intelligence:** Use relevant historical evidence and efficient retrieval to interpret recruitment developments without sending every email to an LLM.
- **Lifecycle tracking:** Maintain application stages, chronological events and supporting evidence while handling repeated rounds, skipped stages and out-of-order communications.
- **Schedules and actions:** Extract interviews, assessments, compensation information, deadlines and tasks requiring attention.
- **Notifications:** Deliver actionable mobile push notifications with deep links to relevant records.
- **User experience:** Provide an installable Android PWA, mobile-first dashboard, desktop Kanban, application timelines, basic statistics and appropriate read-only offline access.
- **User control:** Support manual corrections, ambiguity review, reversible automated decisions and synchronization recovery.

## Product principles

- Automation by default; manual intervention when necessary.
- AI interprets and proposes; deterministic business logic validates and executes.
- Evidence before assumptions. Unknown information remains unknown.
- Accurate application matching before automatic record creation.
- Explainable, auditable and reversible decisions.
- Privacy, security and strict user data isolation by design.
- Local AI inference wherever practical, with unnecessary inference avoided.
- Reliable synchronization and recovery rather than dependence on perfect event delivery.
- Read-only mailbox access. No sending, deleting or modifying external communications in the MVP.

Kairo manages known recruitment activity; it cannot automatically discover events that occur outside its authorized observation channels.

## Application lifecycle

The intended application stages are:

`Applied` · `Acknowledged` · `Shortlisted` · `Assessment` · `Interview` · `HR Discussion` · `Negotiation` · `Offer Received` · `Hired` · `Rejected` · `Withdrawn` · `Closed`

Recruitment processes are not necessarily linear. Opportunities are distinguished from confirmed applications, and application stages are independent of schedules, pending actions and historical events. Detailed transition rules and edge cases are defined in the business logic specification.

## Conceptual workflow

```mermaid
flowchart TD
    A[Authorized recruitment communications] --> B[Discovery and classification]
    B --> C[Application matching and context retrieval]
    C --> D[Evidence-backed interpretation]
    D --> E[Deterministic business validation]
    E -->|Valid| F[Update application and history]
    E -->|Ambiguous| G[Manual review]
    E -->|Invalid| H[Reject proposed change]
    F --> I[Dashboard, actions and notifications]
    G -->|User resolution| E
```

This illustrates product behavior, not a finalized service architecture or processing pipeline. Deterministic paths may bypass AI when appropriate.

## Project documentation

| Document | Responsibility | Status |
| --- | --- | --- |
| [REQUIREMENTS.md](docs/REQUIREMENTS.md) | Product scope, functional and non-functional requirements, acceptance criteria and constraints | Accepted baseline; proposed policy targets remain reviewable |
| [BUSINESS_LOGIC.md](docs/BUSINESS_LOGIC.md) | Domain rules, entity resolution, lifecycle management, automation and edge cases | Draft prepared for architecture planning |
| [Architecture.md](docs/Architecture.md) | System design, interfaces and operations | MVP stack selected |
| [ROADMAP.md](docs/ROADMAP.md) | Development sequence, manual checks and release gates | Phase 5 underway |
| README.md | Project overview and developer entry point | Initial version |

Read the requirements and business logic before making architectural or implementation decisions. Significant changes should be reflected in the relevant authoritative document rather than silently introduced in code.

## Engineering direction

Develop and deploy on Senyu, with LAN-only client access. The selected stack is Django REST Framework, React with TypeScript and Vite, containerized PostgreSQL for data and background jobs, local Ollama, Gmail with Pub/Sub pull, Web Push with VAPID, Docker Compose and Caddy. Testing is primarily manual. See the [roadmap](docs/ROADMAP.md) for the current sequence and verification steps.

### Initial deployment environment — Senyu

| Component | Environment |
| --- | --- |
| Operating system | Ubuntu Server 26.04.1 LTS |
| CPU | Intel Core i5-12400F |
| RAM | 32 GB |
| GPU | AMD Radeon RX 7600, 8 GB VRAM |
| Runtime capabilities | Docker and Ollama |

The application should operate reliably within this environment without assuming that all users or future deployments have identical hardware.

## Development approach

Kairo is both a useful personal application and a practical engineering project. The goal is to develop software and applied AI expertise through real product delivery, not to introduce technologies simply to demonstrate them.

The project owner implements most core application logic. Codex acts as the primary repository-aware engineering partner for architecture, planning, documentation, debugging and code review. ChatGPT supports product requirements, business logic and engineering discussions.

Development should proceed incrementally through meaningful, testable capabilities. Business invariants, privacy boundaries, replay safety, failure recovery and regression tests are first-class concerns. Evaluate AI behavior against representative, privacy-safe recruitment scenarios before enabling consequential automation.

### Planned milestones

1. Architecture and repository foundation.
2. Gmail authorization, ingestion, synchronization and recovery.
3. Recruitment intelligence, application matching and lifecycle management.
4. Mobile-first application experience, schedules, actions and timelines.
5. Push notifications, offline access, security, evaluation, backup and deployment readiness.

These are indicative product milestones; implementation sequencing will be established in the architecture and development plan.

## Getting started

See [Running Kairo on Senyu](docs/DEVELOPMENT.md) for setup, verification, workers and isolated backup checks.

Do not commit OAuth credentials, mailbox tokens, private recruitment communications, production secrets or user data. Use privacy-safe fixtures for development and testing.

## Scope boundaries

The initial release is a reliable personal application, not a public SaaS launch. Automated job applications, external email modification, résumé generation, interview coaching, native mobile applications, additional communication providers and commercialization are outside MVP scope. Public distribution requires separate security, privacy and Google OAuth readiness checks.

## License

Not yet selected.
