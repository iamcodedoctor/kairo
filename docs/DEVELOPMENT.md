# Running Kairo on Senyu

Use synthetic users and data. Run commands from the repository root with Docker Compose, uv, Node 26, npm and OpenSSL installed. For an isolated regression run, execute `./infra/check.sh`. It installs locked dependencies, checks Python and TypeScript, builds the frontend, creates a disposable PostgreSQL stack, runs migrations, Django tests and a real worker crash test, then removes its own containers and volumes.

## Local editing

Copy `.env.example` to `.env` only on a fresh checkout. Set separate random passwords and a Django secret. Use `openssl rand -hex 40` for each. Keep DB_NAME equal to POSTGRES_DB. The development role owns its tables. Use the full stack below for runtime role verification.

```bash
docker compose up -d --wait db
cd backend
uv sync --frozen
uv run python manage.py migrate
uv run python manage.py createsuperuser
uv run python manage.py runserver 127.0.0.1:8000
```

In a second terminal run `cd frontend && npm ci && npm run dev`. Open http://127.0.0.1:5173. Create ordinary accounts through the development admin at http://127.0.0.1:8000/admin/. Public registration is disabled. For a remote shell, use the port forwarding examples in helper_commands.txt.

## Isolated HTTPS stack

Use a fresh `.env.stack` based on `.env.stack.example`. Set unique generated values for each password and DJANGO_SECRET_KEY. Keep the stack project name and credentials distinct from development. The initialization scripts create the two database roles on first boot. Protect the file with mode 600.

```bash
stack() { docker compose --env-file .env.stack -f compose.stack.yaml "$@"; }
stack up -d --build
stack run --rm --no-deps migrate python manage.py createsuperuser
stack run --rm --no-deps migrate python manage.py shell -c 'from kairo.accounts.models import User; print(User.objects.get(username=input("Username? ")).pk)'
```

Set WORKER_OWNER in .env.stack to the provisioned UUID. Start processing with `stack --profile jobs up -d --build`. Each worker and scheduler pair serves one explicit owner. To run an additional pair use the management commands below for the other UUID. The API and workers use kairo_runtime. The migrate service owns DDL and applies runtime grants. Only Caddy publishes a port. Use `stack --profile jobs down` to stop with volumes preserved.

The default origin is https://localhost:8443. Caddy issues its own certificate. Export its public CA with `stack cp web:/data/caddy/pki/authorities/local/root.crt /tmp/kairo-ca.crt`. Test with `curl --cacert /tmp/kairo-ca.crt https://localhost:8443/api/v1/ready/`. For LAN deployment set KAIRO_HOST to the intended DNS name and KAIRO_BIND to Senyu's LAN address. Check firewall boundaries and certificate trust before device testing. Keep admin, PostgreSQL and inference off public interfaces.

## Jobs and ownership

Use these commands from backend/ with an active user's UUID in OWNER. In the full stack substitute `stack exec api python` for `uv run python` and run from the repository root.

```bash
uv run python manage.py runscheduler --owner "$OWNER" --once --hourly-probe
uv run python manage.py runworker --queue maintenance --owner "$OWNER" --once
uv run python manage.py runscheduler --owner "$OWNER" --once
```

The optional probe deduplicates by UTC hour. Omit --once for continuous operation. Acknowledgment checks owner, generation, current token and lease expiry. A successful transaction emits one outbox event. The scheduler records completion on the command receipt. Long jobs renew every 100 seconds. Retries use bounded exponential backoff with jitter, then park after five attempts by default. Inspect authenticated GET /api/v1/metrics/ and /api/v1/jobs/{id}/. After resolving the failure, run `uv run python manage.py retryjob --owner "$OWNER" JOB_UUID`.

For HTTP replay tests use a signed-in session, X-CSRFToken and a UUID Idempotency-Key on POST /api/v1/jobs/test/ with JSON {"delay":0}. Expect 202 and the same Location on replay, 409 for a changed delay and 404 from another owner. Only maintenance.test is executable. Handlers with external effects will need their own idempotency and resource generation checks.

PostgreSQL denies unscoped reads of preferences, jobs, receipts and events. For diagnostics use `with owner_scope(user.pk):` from kairo.accounts.scope and filter by owner. Obtain the owner from a trusted session or worker. The account lifecycle helpers freeze sessions and jobs and can clean up operational rows of a frozen account. Full erasure remains a later privacy workflow.

## API contracts and backups

Regenerate the client types after API changes. The generator has its own TypeScript 5 dependency because the frontend uses TypeScript 6.

```bash
npm ci --prefix infra/openapi
(cd backend && uv run python manage.py spectacular --validate --fail-on-warn --file /tmp/kairo-schema.yaml)
infra/openapi/node_modules/.bin/openapi-typescript /tmp/kairo-schema.yaml -o frontend/src/lib/schema.ts
```

For the full stack, set BACKUP_KEY_FILE to the path of a separately stored, protected file containing a random passphrase. Set STACK_ENV if the stack uses a different env file. With GnuPG installed, run `infra/backup.sh /protected/path/kairo.dump.gpg` and `infra/check-restore.sh /protected/path/kairo.dump.gpg`. The restore check uses an offline disposable PostgreSQL container and reports table counts. It never activates a restored database. Select off-host storage and implement deletion exclusions before live data.

## Phase 2 offline mailbox

Run `./infra/check.sh` from the repository root to run the isolated fake mailbox automatically. The check creates two synthetic accounts, drives the sync worker, verifies a second pass and removes the disposable database. No Google project, mail or model access is needed. To inspect the same demo by hand, use a dedicated development account with no existing connection. From backend/ set OWNER to its UUID.

```bash
uv run python manage.py migrate
uv run python manage.py mailbox_demo connect --owner "$OWNER"
uv run python manage.py runworker --queue sync --owner "$OWNER"
```

In another backend shell with the same OWNER, run the following. Leave the worker running until the first status reads done with zero pending sources.

```bash
uv run python manage.py mailbox_demo status --owner "$OWNER"
uv run python manage.py mailbox_demo sync --owner "$OWNER"
uv run python manage.py mailbox_demo status --owner "$OWNER"
```

The demo expects seven ready sources and one unrelated newsletter. Three messages are excluded during listing. Ready means the message could be parsed. No interpretation, alert or recruitment write occurs. The worker discards normalized text and retains only references, timestamps, state and content flags. The mailbox command also accepts pause and disconnect. Connect resumes the same demo mailbox. Stop the worker with Ctrl+C. The jobs profile includes a sync worker and a scheduler that checks for dirty or overdue demo mailboxes. The development defaults are a 30-day historical window and 15-minute catch-up.

### Implementation boundaries

- `mailbox/providers.py` defines transport interfaces. `fakes.py` supplies the synthetic mailbox and a pull queue. The command reconstructs a deterministic fixture set for each job. Changes, dropped notifications and provider errors are injected in-process in tests.
- `sync.py` saves a watch anchor before listing. Every page commits source references, work and checkpoint together. A change signal increments a counter and acknowledgment runs after commit. Cursor expiry triggers a new scan from the original authorized start. Run records preserve unfinished intervals and errors. The cursor describes discovery, independently of individual fetch results.
- `processing.py` checks generation, lease, source revision and owner before recording outcomes. `parsing.py` handles common MIME, quotation and signature formats. Text from HTML and calendar fields remains untrusted. Unsupported files are flagged. Bulk promotion filtering is a conservative heuristic. No parser output is sent to a model.
- To inspect the synthetic input in a Django shell, use `from kairo.mailbox.fakes import fixtures`, `from kairo.mailbox.parsing import normalize`, `from django.utils.timezone import now`, then `normalize(fixtures(now()).fetch("sent")[1])`. This shows the candidate reply separately from a quoted rejection.
- The live adapter will need encrypted credentials, provider identity checks, bounded downloads, real subscription routing and consent. Keep it separate from the fake identity namespace. Verify real calendar, attribution and history edge cases on an authorized test mailbox before trusting the live path.

## Gmail integration test on Senyu

Use a dedicated authorized Google test account containing synthetic messages. The first consent queues an import. The UI defaults to seven days for a limited test. A reconnect to the same mailbox resumes saved coverage. Disconnect before switching mailboxes.

1. Start the development database with `docker compose up -d --wait db`. Install dependencies and migrate as above. The OAuth web-client file belongs in secrets/google-oauth-client.json. Keep secrets/mailbox-v1.key private and recoverable separately from PostgreSQL. On a new installation only, create the 32-byte key with `(umask 077; set -C; openssl rand 32 > secrets/mailbox-v1.key)`. Never regenerate an existing key. Keep DJANGO_SECRET_KEY stable because the subscriber uses it to derive mailbox routing identifiers.
2. Configure local ADC for the impersonated subscriber with subscription consume access. Run `./infra/gmail-dev.sh` from the project root and enter an active Kairo username. This starts the API, Vite, sync worker, scheduler and pull subscriber. The subscriber can start pulling immediately. Stop any existing servers on 5173 and 8000 first. The script disables debugging. Use Ctrl+C to stop it.
3. Forward port 5173 from Senyu to the browser machine if needed. Visit http://localhost:5173/settings using localhost exactly, sign into the same Kairo account, choose the import window and select Connect Gmail. Verify the test account on the consent screen. Google returns to /api/v1/mailbox/callback/ via Vite. Never share callback URLs, credentials or codes.
4. Check the first completed sync, source counts, failed jobs and last success. Compare against known fixture IDs. Test a new arrival during import, a missed hint, pause and resume, revocation and reconnect. Test a second mailbox separately and verify isolation. Do not enable personal mailbox processing before privacy, retention, backup and policy checks. No AI or application writes occur here.

For the full HTTPS stack, set KAIRO_UID in .env.stack to the numeric owner of the 0600 secret files. Set WORKER_OWNER to the test Kairo UUID. Add `-f compose.google.yaml` after `-f compose.stack.yaml` and enable the jobs profile. This opt-in overlay mounts only OAuth client and token key files into the API and sync worker, and the ADC file into the subscriber. Its default origin is https://localhost:8443. Use a trusted certificate and register the exact callback for any changed origin. Run a scheduler and sync worker for each owner. Use a single subscriber with repeated --owner options for multiple provisioned accounts. Unmatched hints remain unacknowledged.

The API uses the read-only Gmail scope. Ingestion pause invalidates outstanding generations. Automation pause records the preference for future decision processing while sync continues. Disconnect deletes the encrypted credential locally, then attempts watch cancellation and grant revocation. If revocation fails, remove Kairo access in the Google account as prompted. Stored source references remain. Typed test errors, mock OAuth and provider behavior are covered by `infra/check.sh`. The suite uses synthetic credentials and never performs live consent.
