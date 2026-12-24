# Kairo

**A self-hosted job application tracker that turns recruitment emails into a timeline.**

Kairo reads Gmail with your permission, connects follow-ups to the right role, and brings interviews, tasks and offers into one dashboard. It runs locally on Linux or Windows with WSL 2.

**Phase 1 complete** · [Run the demo](#run-the-demo) · [Screenshot tour](docs/TOUR.md) · [Connect Gmail](docs/GMAIL.md) · [Architecture](docs/Architecture.md) · [Release notes](PROGRESS.md)

![Kairo showing five active applications, two interviews, one offer and upcoming tasks in the synthetic demo](docs/images/overview.png)

## One company, two roles

You apply for two roles at Northstar Labs. An interview invitation arrives in a new email thread for the Platform Engineer role. A rejection arrives later with no role or application ID.

Kairo advances **Platform Engineer** to Interview, keeps **Product Designer** at Acknowledged and leaves the ambiguous rejection in **Needs attention**. Open the timeline to see the messages behind each decision.

[![Two Northstar Labs applications with separate stages and the Platform Engineer timeline open](docs/images/timeline.png)](docs/TOUR.md)

| Explore | What to look for |
| --- | --- |
| [Applications](docs/images/applications.png) · [Board](docs/images/board.png) | Switch views, filter by stage, edit notes and archive completed searches. |
| [Review](docs/images/review.png) | Inspect uncertain messages, correct an association and undo a decision. |
| [Settings](docs/images/settings.png) | Choose an import window, connect a test mailbox and set the display time zone. |
| [Mobile overview](docs/images/overview-mobile.png) | Check upcoming tasks and interview counts on a narrow screen. |

## Run the demo

The included synthetic inbox works **without a Google account, Ollama or a GPU**. The demo exercises matching, timeline updates and schedule revisions using fixed messages. Gmail ingestion and model inference are separate options.

Use Linux or WSL 2 with Git, Docker Compose v2, [uv](https://docs.astral.sh/uv/), Node.js 26, npm and OpenSSL. The backend uses Python 3.12. Run both terminals in the same environment.

### 1. Start PostgreSQL and Django

From a fresh checkout, the following commands generate three separate local secrets. An existing `.env` is left intact.

```bash
git clone https://github.com/iamcodedoctor/kairo.git
cd kairo
if [ ! -e .env ]; then
  (umask 077
   sed -e "s/^POSTGRES_PASSWORD=$/POSTGRES_PASSWORD=$(openssl rand -hex 40)/" \
       -e "s/^DB_PASSWORD=$/DB_PASSWORD=$(openssl rand -hex 40)/" \
       -e "s/^DJANGO_SECRET_KEY=$/DJANGO_SECRET_KEY=$(openssl rand -hex 40)/" \
       .env.example > .env)
fi
docker compose up -d --wait db
cd backend
uv sync --frozen --python 3.12
uv run --frozen python manage.py migrate
uv run --frozen python manage.py runserver 127.0.0.1:8000
```

### 2. Start the web app

In a second terminal, from the repository root, run

```bash
cd frontend
npm ci
npm run dev
```

Open [localhost:5173/signup](http://localhost:5173/signup), create a local account named `demo` and sign in. You can also use the empty **My applications** workspace immediately.

### 3. Load the example inbox

From the repository root in a third terminal, run the following command. Substitute your username if you chose another one.

```bash
cd backend
uv run --frozen python manage.py timeline_demo demo --extended --commitments
```

Refresh [Overview](http://localhost:5173/) and select **Demo workspace** in the workspace menu. On a fresh account, expect **5 applications, 2 interviews and 1 offer**. Open Willow Works to see a rescheduled interview and revised compensation. Rerunning the demo preserves prior edits.

Stop both development servers with Ctrl+C and run `docker compose stop db` from the repository root. [Restart instructions, local HTTPS and troubleshooting](docs/DEVELOPMENT.md) are in the setup guide.

## How it works

```mermaid
flowchart LR
    G[Read-only Gmail] --> Q[PostgreSQL job queue]
    Q --> M[MIME and calendar parser]
    M --> E[Evidence checks and local AI]
    D[Synthetic demo] --> T[Timeline rules]
    E --> T
    T --> A[Applications and commitments]
    T --> R[Review]
    R -->|User correction| A
```

- **React and TypeScript** present the same records in the dashboard, list, board and timeline.
- **Django REST Framework and PostgreSQL** handle accounts, owner-scoped queries, background jobs and transactional updates.
- **Gmail and Pub/Sub** provide read-only mail access and change notifications. The [Gmail guide](docs/GMAIL.md) covers OAuth, local model setup and the first sync.
- **Ollama** runs Qwen3 for classification, EmbeddingGemma for candidate retrieval and GPT-OSS for ambiguous matches. Supported messages can create a card even when the first email is an interview invitation.

## Evaluation

On a held-out set of **75 synthetic emails**, Qwen3 8B with two routing rules returned the correct label and a verbatim supporting quote for **63 messages (84%)**. Rules alone matched 44 labels. Two multi-role messages were incorrectly reduced to a single offer.

This benchmark measures one classification configuration. It does not estimate real-inbox accuracy, application matching or end-to-end reliability. [Method and limitations](docs/evaluations/MAILBOX.md) · [Saved results](docs/evaluations/mailbox-v1.json) · [Regression tests](backend/kairo/mailbox/test_tracking.py)

## Scope

Phase 1 is a finished local portfolio project. Use synthetic data or a dedicated test mailbox. Gmail integration stores message references, derived application details and encrypted OAuth credentials locally. The web app is intended for private use on localhost. Public hosting, production hardening and mobile push delivery are outside this release.

[Documentation index](docs/README.md) · [Implementation walkthrough](docs/Architecture.md) · [Verification and limitations](PROGRESS.md)
