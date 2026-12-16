# Kairo development log

## Next session · 2026-12-17 — Collaborative AI experiment

Start with synthetic emails from `backend/kairo/mailbox/fakes.py`. Inspect authored, quoted and forwarded text together. Check installed Ollama models and agree on a model, prompt, output schema and expected labels with the owner before inference. Compare an invitation, a newsletter and a sent reply quoting a rejection for another role. Keep live Gmail and automated writes off. The parser experiment can start without PostgreSQL or the Gmail stack.

## Phase 2 progress

### 2026-12-16 — First live Gmail import and shutdown

- The owner connected Gmail. At shutdown, PostgreSQL showed 14 ready sources, 14 successful fetch jobs and two successful sync jobs. No pending, running or failed sync jobs. Ready means parsed, with recruitment relevance still unknown. Full mailbox coverage has not been independently checked.
- Last successful discovery was 13:56 UTC. The stored watch expiry was December 23 at 13:40 UTC. A successful watch setup does not prove end-to-end Pub/Sub delivery.
- Stopped the Gmail launcher, Django, Vite, sync worker, scheduler and subscriber. PostgreSQL exited cleanly with its named volume retained. No Kairo ports remained open. Gmail remains authorized. Initial development data includes three pending maintenance tests and one expired maintenance test lease, left untouched.
- For a later live session, start PostgreSQL with `docker compose up -d --wait db`, then use `./infra/gmail-dev.sh`. Check connection health and catch-up after downtime. Reconnect if Google requires it. Restart any old Django shell before querying.
- Open Phase 2 checks include known fixture coverage, live notification delivery, restart, history expiry, revocation and switching accounts. See [the roadmap](docs/ROADMAP.md#phase-2--observe-gmail-reliably).


### 2026-12-16 — Google integration before first consent

Batch B now includes Gmail OAuth with session state and PKCE, AES-GCM token storage, refresh and revocation, REST provider, pull subscriber and Settings controls. Applied mailbox.0003_credential in development. Local credentials, project and redirects were validated. ADC refresh and subscription consume permission were checked separately. No messages were pulled or mailbox access authorized by the agent.

The 30-test suite includes mocked provider responses. The isolated worker crash and mailbox smoke checks passed. Chromium exercised mocked consent navigation and pause/resume at 390 and 1280 px. Compose overlay configuration validated. This checkpoint preceded the live import recorded above. See [test launch](docs/DEVELOPMENT.md#gmail-integration-test-on-senyu).


### 2026-12-16 — Offline Gmail intake

**Batch A verified with synthetic data.**  See [offline demo and design](docs/DEVELOPMENT.md#phase-2-offline-mailbox). Keep AI decisions and model experiments collaborative.

- Applied mailbox.0001–0002 to development. Owner-scoped mailboxes, synchronization runs and source references use forced PostgreSQL policies and composite foreign keys. No fixtures were loaded into the development database.
- The isolated check ran 22 Django tests, including 1,000 references and 100 repeated changes yielding exactly 1,000 fetch jobs. Covered page rollback, expired page and history cursors, mail arriving mid-import, duplicate hints, silent changes, quota backoff, revoked access, pause during an in-flight read, stale lease rejection and owner isolation.
- The runtime-role demo exercises the registered sync handlers and replay against synthetic mail. T38 checks attribution only. AC-10 and AC-11 still require live provider verification. No Gmail credentials, private emails, AI calls or application records are involved.

## Phase 1 progress

[Phase 1 roadmap and exit criteria](docs/ROADMAP.md#phase-1--build-the-repository-foundation)

**12 of 12 foundation steps complete with synthetic data.** [Setup and verification](docs/DEVELOPMENT.md)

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
