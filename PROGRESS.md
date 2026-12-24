# Phase 1 complete

**24 December 2026 · Local portfolio release**

Kairo now covers a job search from the first visible recruitment email through interview scheduling, assessment tasks, offers and manual corrections. The release includes a self-contained demo and an optional Gmail workflow. This page records the finished scope. The [original development log](docs/archive/PROGRESS.md) preserves earlier experiments and milestone names.

[Run Kairo](README.md#run-the-demo) · [Explore the UI](docs/TOUR.md) · [Inspect the architecture](docs/Architecture.md)

## What shipped

| Area | Delivered behavior |
| --- | --- |
| Tracker | Overview, list, board, search, notes, stage history, archive and restore. |
| Mailbox | Read-only Gmail OAuth, initial imports, history sync, Pub/Sub notifications and scheduled catch-up. |
| Interpretation | MIME and calendar parsing, local classification, evidence checks and candidate retrieval. |
| Matching | First-contact cards, separate roles at one company, cross-thread associations and duplicate protection. |
| Corrections | Searchable review, reassignment, split, merge, undo and explicit rechecks of eligible messages. |
| Commitments | Interview revisions, task deadlines, compensation history and local reminder planning. |
| Operations | PostgreSQL-backed jobs, owner-scoped data access, worker recovery and a local HTTPS example. |

## Verification

| Check | Observed result |
| --- | --- |
| Django regression suite | 142 tests passed using an isolated PostgreSQL test database. |
| Client and Python checks | Frontend lint, TypeScript build, Ruff lint and formatting passed. |
| Fresh synthetic workspace | Five applications, two interviews and one offer after loading the extended demo with commitments. |
| Browser walkthrough | Seven screenshots captured from the running client with synthetic data, including a 390-pixel mobile viewport. |
| Initial import regression | An interview with an unsupported attachment and a screening receipt both created records from messages that predated tracking activation. |
| Controlled classifier evaluation | 63 of 75 held-out synthetic emails matched both the expected label and an exact supporting quote. [Protocol and caveats](docs/evaluations/MAILBOX.md). |

## Lessons from the implementation

An interview invitation can arrive before the tracker has seen an application receipt. Waiting for a complete history hid valid opportunities. Kairo now accepts supported first contact, leaves missing job titles blank and checks later evidence before filling them in.

A readable invitation can also contain a PDF or an inline image. Kairo processes the supported text and calendar parts. A message whose only useful content is in an unsupported attachment still needs review.

## Release boundary

Phase 1 closes development for this local showcase. It does not claim production readiness, public hosting, universal email understanding, external push delivery or independently validated real-world accuracy. Earlier roadmaps describe ideas beyond this release.
