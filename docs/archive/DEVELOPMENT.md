> **Historical reference** · These notes use the original development milestones and host configuration. See the [Phase 1 release](../../README.md) for current features and setup.

# Running Kairo on Senyu
For the local synthetic model benchmark, see [AI evaluation](../evaluations/MAILBOX.md).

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

In a second terminal run `cd frontend && npm ci && npm run dev`. Open http://127.0.0.1:5173. While signed out, choose **Create account** or open http://127.0.0.1:5173/signup. Registration is enabled only in development. Set `KAIRO_SIGNUP_ENABLED=False` to disable it locally. For a remote shell, use the port forwarding examples in helper_commands.txt.

### Automatic local workers

On Linux the normal development `runserver` starts a supervisor with debugging off. Keep Django running. Committed queue writes wake the supervisor through PostgreSQL notifications. A five-second fallback schedules due syncs, recovers expired leases, delivers completion events and starts eligible workers. Workers exit when idle. The supervisor reuses manual processes from the same backend directory and manages one Pub/Sub listener for active Google accounts. Set up subscriber credentials as described below. The 15-minute catch-up still works if Pub/Sub is unavailable.

Connect Gmail in Settings. New connections automatically analyze the selected import window and new arrivals, create application cards and link follow-ups. **Gmail tracking** shows progress and lets you turn tracking off. Enabling tracking includes the selected history. Existing paused or disabled accounts stay that way. Local Ollama and the configured models must be available for inference. Pausing ingestion stops mailbox work. Pausing automation leaves sync active. The supervisor never starts the test sender.

Set `KAIRO_AUTO_WORKERS=False` to use manual workers and the configured debug setting. The dedicated Gmail launcher manages its own processes. With automation disabled, `./infra/gmail-dev.sh --sync-only` can run alongside Django and Vite for one Kairo username. Production Compose continues to use explicit worker services.

## Application tracker

Use the two local editing terminals above with the existing Kairo login. No Gmail launcher, sender, worker or Ollama process is needed. Run migrations first on a fresh installation.

- **Demo workspace** appears in development for the owner of the frozen synthetic dataset. The initial 200 application previews and 100 review items are derived from provisional labels. Each row represents one email, so counts can include several messages about one application. Missing dates stay blank. Open a row to inspect its source email. Editing a preview stores an owner-specific override in PostgreSQL and leaves the benchmark unchanged.
- **My applications** starts empty. Choose it before adding personal records. The workspace selector remembers the choice for the tab. Create applications, add notes and dates, or edit stages from the list, board or overview. Send an item to Review by changing its stage to Review. Archive removes it from active views. Restore brings it back.
- The timeline records edits and stage changes. The separate timeline demo below also links multiple synthetic messages to one application.

### Phase 3 timeline demo

Use an existing development username. From the repository root run

```bash
cd backend
uv run python manage.py migrate
uv run python manage.py timeline_demo YOUR_USERNAME --extended
```

Refresh the tracker and choose **Demo workspace**. Search for Northstar Labs. The Platform Engineer record should show an acknowledgment and a later Interview invitation from different threads. The Product Designer record should remain Acknowledged. Expand an email in the timeline to inspect the synthetic text, message, thread and source revision. In **Review**, expand the rejection marked **Unclear candidacy**. Select a destination to preview the stage changes, cancel or confirm, then open the destination to undo the assignment. Unlink returns an email to Review. Dismissed messages remain expandable for undo. If the last evidence leaves an application without a manual stage, that record moves to Review.

Rerunning the command preserves prior edits, dismissals and assignments. It creates persistent demo records and a disconnected synthetic mailbox for that user, even without a benchmark dataset. It never connects to Google, starts a worker or runs a model. The existing frozen previews and personal records are excluded from candidate matching. There is no write path from Gmail shadow classification.

The optional `--extended` flag adds recruiter conversations and a two-fact update. On a fresh demo with no other records, expect nine messages, ten facts, four applications, one interested opportunity and one unassigned rejection. Cedar Systems stays under **Recruiter opportunities**. Ridge Studio converts once to Interview and retains the original outreach. River Tools advances from Acknowledged to Shortlisted within one message.

To exercise reconciliation, expand the Northstar interview, choose **Split into a separate record** and preview the split. Use the destination selector on either record to merge the matching pair again. A merge moves the entire evidence set to the selected survivor. Resolve conflicting identifiers and manual fields first. Undo operates on the latest correction batch for that evidence. It preserves later independent events and refuses stale changes to the same evidence. Personal records and benchmark previews are outside this synthetic workflow.

The deterministic rules support a bounded set of authored assertions and subject-plus-body notifications, with up to 20 assertion lines per message. Optional effective timestamps must have an offset. Otherwise the demo uses receipt time. Unknown formats do not write to the tracker. Explicit conflicts stay unassigned. Per-source ordinals prevent duplicate effects. Reprocessing a changed revision cannot silently replace a decision.

Candidate lookup checks the owner, mailbox, employer, role, application ID, requisition, agency, recruiter and thread. The provisional retrieval limit is 25 candidates. Without a matching application ID, supporting thread or recruiter evidence must fall within 120 days. Terminal outcomes and reopening need stronger evidence. Gmail links are built only for available Google message references on the recorded revision. Verify navigation with a dedicated Google account in Phase 8.

### Phase 4 commitments demo

From the repository root, use an existing development username and run

```bash
cd backend
uv run python manage.py migrate
uv run python manage.py timeline_demo YOUR_USERNAME --commitments
```

This adds persistent synthetic records to **Demo workspace**. It uses the same disconnected mailbox as the Phase 3 command. It does not read Gmail, send messages, run inference or schedule external delivery. Rerunning the command preserves edits and the original dates, which are relative to the demo mailbox creation time.

1. Find **Willow Works** in Applications. Open the engineering panel history to compare the original date and its replacement. Only the confirmed replacement can have reminder intents.
2. Check the two timed requests and the references task with an ambiguous IST deadline. Open **Review**, choose that issue, edit the task and supply the actual IANA zone if known. Preview the revision and its reminder times before saving.
3. Complete, dismiss or reopen a task. Check that application stage stays unchanged. Inspect the amended base range and the separate bonus in compensation history.
4. Rerun the command. Confirm the revision history, assignment and manual changes are intact. On a fresh run, the five Willow Works emails yield eight revisions and six eligible reminder intents.

Saved applications also support manual entries. Save the parent application before adding commitments. Use ISO dates or times, such as `2027-03-18` or `2027-03-18T14:00` with `America/New_York`. Exact timestamps can include an offset instead. The display zone in Settings never supplies missing source evidence. Dates without times have no timed reminders. Ambiguous or nonexistent local times need clarification.

The [calendar reader](../../backend/kairo/applications/schedules.py) handles bounded non-recurring textual VEVENTs, sequence changes, cancellations and explicit instance identifiers. It skips alarms and rejects unsupported recurrence rules. The [synthetic mail rules](../../backend/kairo/applications/detail_mail.py) accept explicit task references and attributed pay statements. They do not parse documents or arbitrary free-form correspondence. An attachment-only offer needs review. Meeting links require a user click and must use HTTPS.

[Reminder planning](../../backend/kairo/applications/commitments.py) uses the proposed 24-hour and 1-hour offsets for confirmed appointments, and 24-hour and 2-hour offsets for exact task deadlines. At most one missed offset remains eligible within a live window. Reassignment, split, merge and undo keep revisions together and recompute eligibility. Delivery, device settings and quiet hours belong to Phase 7.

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
- `sync.py` saves a watch anchor before listing. Gmail reads up to four metadata records concurrently. Each reference and its parse job commit together before the page checkpoint advances. Replaying a partial page reuses message IDs and revision keys. Three parsers can fetch and normalize mail while discovery continues. Interpretation starts on individual ready messages. Kairo serializes local Ollama requests across processes in this checkout. Authenticated browser tabs subscribe to `/api/v1/mailbox/events/` for refresh signals without any mail content. Polling covers dropped events. A change signal increments a counter and acknowledgment runs after commit. Cursor expiry triggers a new scan from the original authorized start. Run records preserve unfinished intervals and errors. The cursor describes discovery, independently of individual fetch results.
- `processing.py` checks generation, lease, source revision and owner before recording outcomes. `parsing.py` handles common MIME, quotation and signature formats. Text from HTML and calendar fields remains untrusted. Unsupported files are flagged. Bulk promotion filtering is a conservative heuristic. The default launcher keeps model inference off.
- To inspect the synthetic input in a Django shell, use `from kairo.mailbox.fakes import fixtures`, `from kairo.mailbox.parsing import normalize`, `from django.utils.timezone import now`, then `normalize(fixtures(now()).fetch("sent")[1])`. This shows the candidate reply separately from a quoted rejection.
- The live adapter uses encrypted credentials, provider identity checks, bounded downloads, subscription routing and consent. Keep it separate from the fake identity namespace. Verify real calendar, attribution and history edge cases on an authorized test mailbox before trusting the live path.

### Checking known message IDs

From `backend/`, run the read-only check after the demo worker finishes. It queries stored references for the active mailbox and never contacts Google.

```bash
printf '%s\n' application assessment sent invitation offer newsletter forward untrusted |
  uv run python manage.py mailbox_coverage --owner "$OWNER"
```

Expect `8/8 parsed in window`. The newsletter counts as parsed and unrelated. Drafts, spam and trash are outside this sample.

For an authorized live test, independently record up to 1,000 distinct Gmail API message IDs for eligible test messages, one per line in a private file outside the repository. Use individual message IDs instead of thread IDs or RFC Message-ID headers. Set SAMPLE to that file path and OWNER to the Kairo user UUID.

```bash
uv run python manage.py mailbox_coverage --owner "$OWNER" < "$SAMPLE"
```

Check the reported interval against the expected receipt times. It includes the start and excludes the end of the latest completed discovery run in the current connection generation. Mail arriving during that run can fall after the cutoff. Run Sync now and wait for completion before checking those messages again. A missing ID has no stored receipt time, so check eligibility and timing independently.

Output identifies rows by input line number. Only ready and unrelated messages within the window pass. A nonzero exit means the sample or discovery needs attention. A pass covers only the supplied sample. It cannot establish full mailbox coverage or prove Pub/Sub delivery.

## Mailbox test sender on Senyu

Use two controlled test accounts. Keep the receiving account connected to Kairo. If the Google OAuth project is in Testing, include the sender among its test users. The sender uses the existing web client and registered callback. The separate consent flow requests identity, email and Gmail send permission. It verifies that the Google account matches the entered Gmail address. The receiving mailbox keeps read-only access.

```bash
docker compose up -d --wait db
./infra/gmail-dev.sh --mailbox-test
```

Enter the Kairo username for the receiving mailbox. Forward port 5173 to the same local port when using SSH. Sign into Kairo at http://localhost:5173/mailbox-test using that username. Verify the displayed destination. Select 100, 200 or 300 additional emails, enter the sender’s primary Gmail address and choose **Authorize and send** for that count. Google approval starts delivery immediately. Ordinary launches omit the sender controls and worker.

Keep the launcher running. Closing the page, signing out or pausing Gmail ingestion does not stop sending. Use the sender's pause button. An in-flight send can finish. Restarting with the same flag resumes an authorized running batch. An expired sender grant requires approval again. After an uncertain send, check the sender's Sent folder for the displayed marker before choosing whether to retry. Gmail acceptance alone does not establish inbox delivery. Acknowledgments count routed mailbox notifications, including unrelated changes.

The current batch is stored per Kairo owner in ignored `secrets/mailbox-test/<owner UUID>/batch.json`. Keep this file private. It contains the sender address, synthetic dataset, provisional scenario labels, markers, sender IDs and an encrypted temporary access token until completion. Never use sender IDs for recipient coverage. Do not post this file or commit it. After completion, choose **Start a new batch** and authorize again. Selecting 200 more after the first 100 gives 300 total. On successful approval the prior manifest is preserved in the sibling `completed/<batch ID>.json` directory. Keep these archives private too. For evaluation use the archived manifests plus the latest batch.json. Each sample is an independent plain-text message. Threaded conversations, attachments, and independently verified labels require separate tests.

## Gmail integration test on Senyu

Use a dedicated authorized Google test account containing synthetic messages. The first consent queues an import. The UI defaults to seven days for a limited test. A reconnect to the same mailbox resumes saved coverage. Disconnect before switching mailboxes.

1. Start the development database with `docker compose up -d --wait db`. Install dependencies and migrate as above. The OAuth web-client file belongs in secrets/google-oauth-client.json. Keep secrets/mailbox-v1.key private and recoverable separately from PostgreSQL. On a new installation only, create the 32-byte key with `(umask 077; set -C; openssl rand 32 > secrets/mailbox-v1.key)`. Never regenerate an existing key. Keep DJANGO_SECRET_KEY stable because the subscriber uses it to derive mailbox routing identifiers.
2. Configure local ADC for the impersonated subscriber with subscription consume access. Run `./infra/gmail-dev.sh` from the project root and enter an active Kairo username. This starts the API, Vite, sync worker, scheduler and pull subscriber. The subscriber can start pulling immediately. Stop any existing servers on 5173 and 8000 first. The script disables debugging. Use Ctrl+C to stop it.
3. Forward port 5173 from Senyu to the browser machine if needed. Visit http://localhost:5173/settings using localhost exactly, sign into the same Kairo account, choose the import window and select Connect Gmail. Verify the test account on the consent screen. Google returns to /api/v1/mailbox/callback/ via Vite. Never share callback URLs, credentials or codes.
4. Check the first completed sync, source counts, failed jobs and last success. Compare against known fixture IDs. Test a new arrival during import, a missed hint, pause and resume, revocation and reconnect. Test a second mailbox separately and verify isolation. Do not enable personal mailbox processing before privacy, retention, backup and policy checks. The default launcher does not run inference or write applications.

For the full HTTPS stack, set KAIRO_UID in .env.stack to the numeric owner of the 0600 secret files. Set WORKER_OWNER to the test Kairo UUID. Add `-f compose.google.yaml` after `-f compose.stack.yaml` and enable the jobs profile. This opt-in overlay mounts only OAuth client and token key files into the API and sync worker, and the ADC file into the subscriber. Its default origin is https://localhost:8443. Use a trusted certificate and register the exact callback for any changed origin. Run a scheduler and sync worker for each owner. Use a single subscriber with repeated --owner options for multiple provisioned accounts. Unmatched hints remain unacknowledged.

The API uses the read-only Gmail scope. Ingestion pause invalidates outstanding generations. Automation pause records the preference for future decision processing while sync continues. Disconnect deletes the encrypted credential locally, then attempts watch cancellation and grant revocation. If revocation fails, remove Kairo access in the Google account as prompted. Stored source references remain. Typed test errors, mock OAuth and provider behavior are covered by `infra/check.sh`. The suite uses synthetic credentials and never performs live consent.


### Optional Gmail shadow mode

Use only the dedicated test mailbox. Complete the Gmail setup above, apply mailbox migration 0005 and make sure local Ollama has `qwen3:8b`. Stop any existing Gmail launcher, then run `./infra/gmail-dev.sh --shadow` from the project root. Enter the Kairo username and open [Settings](http://localhost:5173/settings) as that user. With automation unpaused, send a new synthetic invitation to the test mailbox and check the label counts after sync.

The separate worker fetches eligible messages again from Gmail. It may send the subject and parsed authored text of unrelated mail to local Ollama too. This includes eligible messages parsed during initial import. Previously parsed messages are skipped unless reprocessed. The job contains identifiers and revision information. The result stores a label, model and prompt version, plus evidence positions or a review reason when applicable. No email text is saved in the result. A review label creates no review task. No tracker records are changed.

Press Ctrl+C and restart with `./infra/gmail-dev.sh` to disable inference. Unfinished work can resume the next time shadow mode starts.

## Synthetic history replay

On Senyu, start the development database if needed with `docker compose up -d --wait db`. From the project root run `./infra/eval-dev.sh` and enter the Kairo username owning the local synthetic batches. Forward port 5174 if using SSH. Sign in and open [Application histories](http://localhost:5174/evaluation/history) from AI evaluation or Applications. This launcher starts the local evaluation UI and API only.

The private input directory is `secrets/mailbox-test/<owner UUID>/history-v1/`. The simulator files stay outside version control. A fresh clone needs the local fixtures. To generate the initial comparison from the backend directory, run the following with the synthetic owner's UUID in OWNER.

```bash
.venv/bin/python -m kairo.intelligence.evaluation.compare "../secrets/mailbox-test/$OWNER/history-v1"
```

The matcher reads visible text, timestamps, thread identifiers and seed flags from messages.json. It replays follow-ups against prior histories. The evaluator scores links against gold.json. The UI uses cards.json for display names and heuristic event labels for browsing. Multi-role originals have a single seeded card for the continuing role. New job creation and real calendar scheduling are outside this experiment.

Choose **Rerun six comparisons** to refresh the scores using local Ollama with embeddinggemma, qwen3:8b and gpt-oss:20b. Scores exclude manual decisions. **Review queue** shows abstentions. Inspect the message, choose a candidate or another job and save. To reverse a decision, find the message on its new card and choose **Reset to replay**. Review decisions are stored separately by dataset digest and persist across replays. They change the displayed grouping only. They do not alter the gold labels or production records.

## Live follow-up test on Senyu

Run `./infra/gmail-dev.sh --followups` with PostgreSQL available. Enter the Kairo username that owns the completed batch and verified history fixtures. Forward port 5173 over SSH if necessary. Use [Follow-up test](http://localhost:5173/mailbox-test) on localhost. The launcher uses the existing Gmail callback and separate sender grant. The receiver must be the connected test inbox. The original sender must be available for browser consent. The 78 follow-ups are prewritten, including 38 replies. Message dates in the body are simulated.

Expand any message to preview it. Verify both addresses before choosing **Authorize and send 78 emails**. Google approval starts actual delivery immediately. Closing the page or signing out does not pause the worker. Use the pause button and keep the launcher running to observe results. If stopped, the same command resumes an authorized run. If a parent is missing, check the test inbox and Spam. In an uncertain state check the exact marker in Sent before deciding whether to retry. A completed run cannot be sent again through this page.

The separate private followups.json holds delivery checkpoints, temporary encrypted sender access until completion, recipient observations and predictions. The original batch and offline comparison are preserved. Do not share these files. The scorer operates only on matching sender, recipient, subject, content and run marker after Kairo sync has parsed the message. Transport markers are stripped before local inference. The scorer uses the actual recipient thread and previously selected links. It compares with expected links after prediction. It does not enable normal mailbox automation or update personal applications.

The model roles are declared in backend/kairo/intelligence/models_local.py. Qwen3 8B prompt v2 classifies messages and proposes supported fields. Rules and EmbeddingGemma rank histories and GPT-OSS 20B decides unresolved links. The GUI reports link precision among assigned messages. Review and missing messages are separate. Latency includes sender submission, Gmail delivery, sync, observation and inference. Pub/Sub acknowledgments are mailbox signals and may include unrelated changes. A live run of this known dataset tests transport and integration. Accuracy on previously unseen mail still needs a separate evaluation.

## Read-only Gmail preview

For the owner of the completed synthetic follow-up run, launch `./infra/gmail-dev.sh --preview`. This starts sync, the subscriber and the interpretation worker without the sender or sender authorization route. Use [Gmail histories](http://localhost:5173/mailbox-test/history) to review the 25 seeded test jobs. Manual changes are isolated from the original scores, offline replay and personal applications. Use [Gmail preview](http://localhost:5173/gmail-preview) for a separate view of the latest 100 shadow decisions.

For an isolated Kairo login with a dedicated authorized test inbox, run `./infra/gmail-dev.sh --shadow` instead. Select one day in Settings for a small initial test. Connecting imports eligible mail including sent and archived messages. Only one inbox may be connected per Kairo user. Keep personal mail on hold until retention, erasure, backup, Google policy and live recovery checks are complete.

When automation is enabled, newly parsed messages are queued automatically, including initial imports. Earlier messages missing preview results can be queued in batches of up to 25. The live test and preview maintain separate results. The earlier-message count can include already scored test messages. Pausing automation defers new work and resuming processes deferred work. Pausing ingestion stops sync. Signing out does not stop workers.

Qwen3 8B v2 classifies each eligible message locally. Review and unrelated decisions skip linking. Matching considers up to 25 recent non-demo applications and can re-read up to four earlier eligible messages in the same mailbox, prioritizing the current thread. EmbeddingGemma and keyword retrieval rank candidates. GPT-OSS 20B handles unresolved choices. The preview stores labels, evidence positions and suggested references, not raw bodies or embeddings. Preview alone leaves application records unchanged. See [Automatic Gmail tracking](#automatic-gmail-tracking) for the separate write switch. Out-of-order imports or missing context may leave a message without a suggestion.


## Automatic Gmail tracking

Use an authorized test mailbox. Apply migrations with `cd backend && .venv/bin/python manage.py migrate` after starting PostgreSQL. From the project root start `./infra/gmail-dev.sh --shadow`, or use `--preview` for the test owner with live follow-up history. Both use the same mailbox tracking preference. The Gmail grant remains read-only. This is a development feature and does not qualify the primary mailbox for use.

1. In Settings, connect the test receiver and check that ingestion is active.
2. Open [Gmail tracking](http://localhost:5173/gmail-preview) and select **Enable automatic tracking**. If analysis is paused, select **Resume and enable tracking** to resume deferred analysis and enable tracking together. The mailbox stores the activation time. Only eligible messages arriving from this point forward are automatically tracked. Turning tracking off invalidates outstanding write tickets. Changing or revoking the connection clears the preference.
3. Use **My applications** for the persistent cards and **Review** to correct or dismiss unassigned events. Corrections use version checks and support undo. Gmail originals remain accessible by link. The test-history dashboard continues to show its separate seeded results.
4. Earlier messages require explicit selection. **Analyze** queues up to 25 unprocessed messages for classification. **Track** rechecks up to 25 previously analyzed recruitment or review messages against the current tracker. The newest batch is queued oldest first. Context may be incomplete if earlier acknowledgments have not been imported.

A clear incoming application receipt needs a supported company and position. Matching uses owner, mailbox, application IDs, thread, sender, timing and identity evidence. A model suggestion cannot by itself authorize an update. Competing records, conflicting suggestions, incomplete identities, rejections and uncertain schedules need review. Sent replies, outreach and unrelated mail do not create cards. Current automatic extraction supports selected English wording, explicit ISO times with offsets or UTC, single calendar events and selected annual base salary formats with currency codes. No email body is saved in a Gmail timeline event. Sender, role, company, identifiers, event coordinates, dates and supported commitment details are persistent personal data. Disabling tracking does not erase these records.

### Recovering missed Gmail applications

With tracking enabled, open [Review](http://localhost:5173/review), search for a sender and expand an unresolved Gmail event. **Recheck and track if confirmed** rereads that message and checks for a supported interview confirmation or screening receipt. It only updates an untouched review event when the evidence supports a card. Existing assignments, dismissed events and manual corrections are protected. A successful recheck can create a card or update an existing one.

A confirmed interview can start a card with a blank role when there is no competing application. Later evidence from the same recruiter and thread can fill the missing title. Initial screening questions with a matching application receipt create an Acknowledged card with a screening event. Unreadable attachments are skipped. Attachment-only messages still need review.

**Find earlier Gmail from this sender (90 days)** explicitly searches beyond the original import window. It displays up to ten earlier message links from the past 90 days and marks thread matches. It does not import those messages or change the sync window.

Gmail tracking shows classification and validation details for newly processed messages. Set `KAIRO_CLASSIFIER_FALLBACK=True` and restart the development server to try GPT-OSS 20B on ambiguous predictions. This experimental second opinion is off by default pending accuracy and latency benchmarks. It requires supported evidence and cannot approve an offer, rejection or merge.
