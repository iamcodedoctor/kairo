# Deploy Kairo and test a live Gmail account

[README](../README.md) · [Settings walkthrough](GMAIL.md) · [Local troubleshooting](DEVELOPMENT.md#troubleshooting)

For a first live test, use **Linux or WSL 2 with Docker for PostgreSQL**. Run Django, Vite and Ollama on the same Linux host. This is the configuration that turns incoming mail into application cards. Use a dedicated Gmail account you control and test messages with fictional data.

| Goal | Setup | Expected result |
| --- | --- | --- |
| Explore without credentials | [Synthetic demo](../README.md#run-the-demo) | Sample applications and timelines |
| Receive real Gmail updates and create cards | [Full local deployment](#1-start-the-application) | Gmail import, ongoing sync, local AI and automatic tracking |
| Test HTTPS and Gmail ingestion in containers | [Compose with Gmail](#optional-https-compose-deployment) | Read-only sync and parsing, manual tracker, no automatic AI cards |

The application is designed for private testing. Keep the servers on loopback. A remote Linux machine works with [SSH forwarding](#using-a-remote-linux-host). Gmail notifications arrive through a pull subscription, so this setup needs no public webhook or inbound Google connection.

## What you need

| Setting or file | Where to get it | What it does |
| --- | --- | --- |
| `POSTGRES_PASSWORD` and `DB_PASSWORD` | Generated in the [quick start](../README.md#run-the-demo) | Separate database administrator and application credentials |
| `DJANGO_SECRET_KEY` | Generated in the same step | Signs Django data and helps route mailbox notifications. Keep it stable. |
| `GOOGLE_PROJECT` | Your Google Cloud project ID | Identifies the project shared by OAuth, the Gmail watch and Pub/Sub |
| `secrets/google-oauth-client.json` | Download a **Web application** OAuth client | Provides the client ID, client secret and allowed callback URLs |
| `secrets/mailbox-v1.key` | Generate once with OpenSSL | Encrypts saved Gmail OAuth credentials. Must contain 32 raw bytes. |
| `GOOGLE_TOPIC` and `GOOGLE_SUBSCRIPTION` | Create both in Google Cloud | Receive and consume Gmail change notifications |
| Application Default Credentials (ADC) | Run `gcloud auth application-default login` as the user running Django | Allows Kairo to pull and acknowledge notifications |
| Gmail access and refresh tokens | The mailbox owner approves **Connect Gmail** | Kairo obtains and stores these automatically |
| Local models | Download with Ollama | Classification and matching. No paid AI API key is required. |

You do not need a Gmail password in Kairo, an app password, a Google API key or a downloaded service account private key. Keep all credentials outside Git. Do not share OAuth callback URLs containing authorization codes.

## 1. Start the application

Follow [Run the demo, steps 1 and 2](../README.md#run-the-demo) to clone the repository, generate the root `.env`, start PostgreSQL, apply migrations and start both servers. Skip the sample data in step 3. Create a local Kairo account at [Sign up](http://localhost:5173/signup). This login owns the records. Google consent is a separate step.

Use Docker Compose v2, Python 3.12 through uv, Node.js 26 with npm, Git and OpenSSL. For live testing also install [Google Cloud CLI](https://cloud.google.com/sdk/docs/install) and [Ollama](https://ollama.com/download). Run commands from the repository root unless indicated otherwise.

## 2. Set up Google Cloud

Use one project you administer. In the [Google Cloud console](https://console.cloud.google.com/), select the project and copy its **project ID**. A display name or numeric project number will fail Kairo's OAuth configuration check.

### Allow the test account

1. Under **APIs & Services → Library**, enable **Gmail API** and **Cloud Pub/Sub API**.
2. In **Google Auth Platform**, configure Branding with an app name, support email and developer contact. For a personal Gmail test account, select **External** under Audience, keep the app in **Testing** and add the mailbox address under **Test users**.
3. In **Data Access**, add `https://www.googleapis.com/auth/gmail.readonly`. This [restricted Gmail scope](https://developers.google.com/workspace/gmail/api/auth/scopes) permits reading message content, including archived and sent mail. The import window is an application setting, not a limit on Google's grant.
4. Under **Clients**, [create a Web application client](https://developers.google.com/workspace/guides/create-credentials). Add the exact **Authorized redirect URI** below, including the final slash. Download the client JSON after saving.

```text
http://localhost:5173/api/v1/mailbox/callback/
```

The callback goes through the frontend proxy. Do not enter port 8000. If you change the client redirects later, download a fresh JSON file because Kairo checks its local copy as well.

### Create the notification channel

The following Bash commands assume a new topic and subscription. Replace both example values. The subscriber email is the Google identity you will select during ADC login. It can differ from the Gmail test user.

```bash
PROJECT_ID='your-project-id'
SUBSCRIBER_EMAIL='your-cloud-user@example.com'
gcloud auth login
gcloud config set project "$PROJECT_ID"
gcloud services enable gmail.googleapis.com pubsub.googleapis.com
gcloud pubsub topics create kairo-gmail-events
gcloud pubsub topics add-iam-policy-binding kairo-gmail-events \
  --member='serviceAccount:gmail-api-push@system.gserviceaccount.com' \
  --role='roles/pubsub.publisher'
gcloud pubsub subscriptions create kairo-gmail-pull --topic=kairo-gmail-events
gcloud pubsub subscriptions add-iam-policy-binding kairo-gmail-pull \
  --member="user:$SUBSCRIBER_EMAIL" --role='roles/pubsub.subscriber'
gcloud auth application-default login
```

If resources already exist, verify their names, binding and project instead of recreating them. The provisioning identity needs permission to create resources and set their IAM policies. The ADC identity needs subscriber access. On WSL, run ADC login inside the distribution running Django.

Gmail publishes a change hint to the topic. Kairo pulls it and requests the changes through Gmail OAuth. Initial sync establishes a Gmail watch, so the topic and its publisher grant are required even for a manual sync. See [Gmail push configuration](https://developers.google.com/workspace/gmail/api/guides/push) and [local ADC setup](https://cloud.google.com/docs/authentication/set-up-adc-local-dev-environment).

## 3. Install the secrets and models

Edit the existing root `.env`. Keep its generated passwords and Django key. Replace the example project ID and edit existing entries in place. Use short topic and subscription names.

```dotenv
GOOGLE_PROJECT=your-project-id
GOOGLE_ORIGIN=http://localhost:5173
GOOGLE_TOPIC=kairo-gmail-events
GOOGLE_SUBSCRIPTION=kairo-gmail-pull
DJANGO_DEBUG=False
KAIRO_AUTO_WORKERS=True
```

Use the actual path to the downloaded web client. Generate the mailbox key only on a new installation. If you restored an existing database, restore its original key.

```bash
mkdir -p secrets
install -m 600 /path/to/client.json secrets/google-oauth-client.json
if [ ! -e secrets/mailbox-v1.key ]; then
  (umask 077 && set -C && openssl rand 32 > secrets/mailbox-v1.key)
fi
chmod 600 .env secrets/mailbox-v1.key
ollama pull qwen3:8b
ollama pull embeddinggemma
ollama pull gpt-oss:20b
```

If Ollama is installed without a running service, start `ollama serve` in a separate terminal. The backend expects Ollama on its own loopback interface. Run the checks below from the backend host.

## 4. Verify before connecting

Restart [Django and Vite](DEVELOPMENT.md#restart-a-configured-checkout) after changing the environment. Leave both running. The normal development server manages the scheduler, subscriber, sync and interpretation workers. Keep the special demo and shadow launcher variables unset.

```bash
docker compose ps
curl -fsS http://localhost:5173/api/v1/ready/
curl -fsS http://127.0.0.1:11434/api/tags
gcloud pubsub subscriptions describe kairo-gmail-pull --format='value(topic)'
(cd backend && uv run --frozen python manage.py shell -c '
from django.conf import settings
from kairo.mailbox.google import config, redirect_uri
from kairo.mailbox.management.commands.runsubscriber import Pull
config()
Pull()
print("Callback", redirect_uri())
print("Auto workers", settings.AUTO_WORKERS, "Debug", settings.DEBUG)
')
```

Check for a healthy database, API status `ok`, all three model names, the expected topic, the registered callback, `Auto workers True` and `Debug False`. The Python check validates local configuration and ADC discovery without printing secrets. Only a live sync tests consent, IAM and delivery together.

## 5. Receive a live message

1. Sign in at [localhost:5173](http://localhost:5173/). Choose **My applications** if a workspace selector appears.
2. Open **Settings → Start with**, choose **The past day** for an empty test account, then select **Connect Gmail**. Approve access using the listed test account. Wait for the first successful sync in **Inbox activity**.
3. From a different account you control, send the following plain-text message to the connected inbox. Use a new thread.

**Subject** — North Star: Software Engineer Application – Initial Screening Questions

**Body**

> Thank you for applying for the Software Engineer position at NORTHSTAR. As part of our initial screening, we have some questions.

4. Check **Gmail tracking** for analysis progress. In **Overview → Applications**, expect a **North Star** card for **Software Engineer** at **Acknowledged** with an initial screening event. The example assumes no competing record. Use **Sync now** if delivery is delayed.
5. For an end-to-end model test, send a differently worded recruitment email and inspect the classification and evidence in Gmail tracking. The first example can match deterministic rules without calling a model.

![Gmail connection and initial history selection in Settings](images/settings.png)

Each tester needs a Kairo login and an authorized Gmail account. One Kairo user can have one connected mailbox at a time. Keep the app in test mode for this walkthrough. See [Google's OAuth token expiration guidance](https://developers.google.com/identity/protocols/oauth2#expiration) if a test grant expires and requires reconnection.

## Troubleshooting

| Symptom | What to check |
| --- | --- |
| Google blocks access | Confirm the selected account is a test user in the OAuth project. Check organization restrictions for managed accounts. |
| Redirect mismatch | Check scheme, hostname, port and trailing slash in Google, the downloaded JSON and Kairo. Use `localhost` throughout. |
| Browser returns to Settings but sync fails | Confirm Gmail API access, OAuth project ID, topic and Gmail publisher binding. |
| Manual sync works but arrivals are delayed | Check the ADC user, subscription binding and subscriber logs. Kairo also checks for missed updates after 15 minutes. |
| Mail arrives but no card appears | Check **My applications**, analysis pause state, the selected date range, Ollama models, **Gmail tracking** and **Review**. |
| The previous import range is unchanged | Reconnection resumes saved coverage. Use a fresh test account for a clean first-import test. |

Signing out does not stop background work. Use **Pause sync** or **Disconnect** in Settings. Disconnecting preserves local history. Back up PostgreSQL, the mailbox encryption key and the Django secret before moving the installation.

## Using a remote Linux host

Run the full local setup on the server. In a terminal on the computer with your browser, forward the frontend port and keep the SSH session open.

```bash
ssh -N -L 127.0.0.1:5173:127.0.0.1:5173 user@your-server
```

Use the same localhost URL and OAuth redirect as above. Vite forwards API calls on the server. Keep PostgreSQL, Django, Vite and Ollama off public interfaces.

## Optional HTTPS Compose deployment

This route tests **Gmail ingestion and the manual tracker**. The supplied [Google overlay](../compose.google.yaml) and [stack](../compose.stack.yaml) run sync, parsing and subscriber processes. They do not provide the automatic interpretation supervisor. Choose the local setup above for automatic cards.

1. Complete [Local HTTPS stack](DEVELOPMENT.md#local-https-stack), including account creation. Keep the same shell with the `stack` function. Trust only your own Caddy local CA in the test browser.
2. Follow the Google setup above, adding `https://localhost:8443/api/v1/mailbox/callback/` as an authorized redirect. Download the updated JSON and install it and the mailbox key in `secrets/`. The overlay expects ADC at `$HOME/.config/gcloud/application_default_credentials.json`.
3. Find the file owner's numeric UID and the Kairo account UUID. Enter the username when prompted.

```bash
stat -c '%u %n' secrets/google-oauth-client.json secrets/mailbox-v1.key \
  "$HOME/.config/gcloud/application_default_credentials.json"
stack run --rm --no-deps migrate python manage.py shell -c \
  'from kairo.accounts.models import User; print(User.objects.get(username=input("Username? ")).pk)'
```

4. Set the following values in `.env.stack`, replacing the existing blank `WORKER_OWNER`. Use a common file owner able to read all three mounted files. Preserve the generated stack credentials, including `RUNTIME_PASSWORD`.

```dotenv
KAIRO_UID=your-numeric-uid
WORKER_OWNER=your-kairo-user-uuid
GOOGLE_PROJECT=your-project-id
GOOGLE_ORIGIN=https://localhost:8443
GOOGLE_TOPIC=kairo-gmail-events
GOOGLE_SUBSCRIPTION=kairo-gmail-pull
```

5. Start the overlay from the repository root. This configuration serves one specified worker owner.

```bash
gmail_stack() {
  docker compose --env-file .env.stack -f compose.stack.yaml -f compose.google.yaml --profile jobs "$@"
}
gmail_stack config --quiet
gmail_stack up -d --build
gmail_stack ps
```

Open [HTTPS Settings](https://localhost:8443/settings), connect the authorized test account and verify sync status. Inspect `gmail_stack logs --tail=50 sync-worker subscriber` locally if needed. Avoid sharing raw logs or environment dumps. Stop this deployment with `gmail_stack down` to retain its database volume.
