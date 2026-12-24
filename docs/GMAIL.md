# Optional Gmail setup

[Deploy and test a live Gmail account](DEPLOYMENT.md) · [Run the demo first](../README.md#run-the-demo) · [Local setup](DEVELOPMENT.md) · [How matching works](Architecture.md)

Use the ordinary Linux or WSL development servers and a dedicated Gmail test account. The synthetic demo and manual tracker need none of the following services.

**Before connecting**, understand that the Gmail grant allows read access across the mailbox, including sent and archived mail. The normal integration does not send, delete or relabel messages. Kairo processes message bodies in memory and stores references, decision metadata and application details locally. Signing out leaves background sync running. Use **Pause sync** or **Disconnect** in Settings when finished. Disconnecting preserves local history.

## 1. Prepare local inference

Install Ollama on a host accessible from the backend at `http://127.0.0.1:11434`. Start its service if needed. From the environment where Django runs, verify the endpoint.

```bash
ollama pull qwen3:8b
ollama pull embeddinggemma
ollama pull gpt-oss:20b
curl -fsS http://127.0.0.1:11434/api/tags
```

| Model | Role |
| --- | --- |
| Qwen3 8B | Classify a message and identify supporting text. |
| EmbeddingGemma | Rank related application histories for matching. |
| GPT-OSS 20B | Compare unresolved matches. Also available as an experimental second classifier. |

If Ollama runs on Windows, run the pull commands there and check the endpoint from WSL. The demo is a lighter option if your machine cannot host the models.

## 2. Configure one Google Cloud project

1. Enable the Gmail API and Cloud Pub/Sub API in your project. Configure the OAuth consent screen and add your dedicated account as a test user where required.
2. Create a [web application OAuth client](https://developers.google.com/workspace/guides/create-credentials). Register this exact redirect URI, including its trailing slash.
   ```text
   http://localhost:5173/api/v1/mailbox/callback/
   ```
3. Download the web client JSON. Kairo requests the `https://www.googleapis.com/auth/gmail.readonly` scope.
4. Create a Pub/Sub topic named `kairo-gmail-events` in the OAuth project. Grant **Pub/Sub Publisher** on that topic to `gmail-api-push@system.gserviceaccount.com`. Kairo calls Gmail's watch endpoint during initial sync. [Google's Gmail push guide](https://developers.google.com/workspace/gmail/api/guides/push) describes this permission.
5. Create the pull subscription `kairo-gmail-pull` on that topic. Grant **Pub/Sub Subscriber** on the subscription to the identity used by the local subscriber. Configure [Application Default Credentials](https://cloud.google.com/docs/authentication/set-up-adc-local-dev-environment) in the environment that runs Django. For example, with the Google Cloud CLI and an authorized development account, use `gcloud auth application-default login`.

The browser OAuth grant reads mail. The subscriber credentials receive change notifications. Missing subscriber access can delay updates even when Gmail consent succeeds. The 15-minute catch-up check still requires a working Gmail watch configuration.

## 3. Configure Kairo

Add these entries to the existing root `.env`. Replace the project ID and update any existing duplicate setting in place.

```dotenv
GOOGLE_PROJECT=your-google-cloud-project-id
GOOGLE_ORIGIN=http://localhost:5173
GOOGLE_TOPIC=kairo-gmail-events
GOOGLE_SUBSCRIPTION=kairo-gmail-pull
DJANGO_DEBUG=False
KAIRO_AUTO_WORKERS=True
```

From the repository root, store the client file and generate the 32-byte encryption key once. Replace the example download path.

```bash
mkdir -p secrets
install -m 600 /path/to/downloaded-client.json secrets/google-oauth-client.json
if [ ! -e secrets/mailbox-v1.key ]; then
  (umask 077 && set -C && openssl rand 32 > secrets/mailbox-v1.key)
fi
wc -c secrets/mailbox-v1.key
```

Keep the key, OAuth file and `DJANGO_SECRET_KEY` private and stable. Back up the encryption key separately from the database. Replacing it makes existing encrypted mailbox credentials unreadable.

## 4. Connect and verify

Restart the [local servers](DEVELOPMENT.md#restart-a-configured-checkout). The standard Django development server starts the worker supervisor. Leave both servers running. The special-purpose scripts under `infra/` are unnecessary for this workflow.

1. Sign in at [localhost:5173](http://localhost:5173/) and choose **My applications**. Use `localhost` consistently for Gmail.
2. Open **Settings → Start with**. Choose 7 days for a small test or 30 days for more history. The first import covers that window. Reconnecting the same account resumes its saved coverage.
3. Select **Connect Gmail** and approve read-only access for the test inbox. New automatic connections analyze the selected history and new arrivals.
4. Check **Settings → Inbox activity** for sync status and **Gmail tracking** for analysis results. Open **Overview** for cards and upcoming commitments. A completed fetch and a completed interpretation are separate steps.
5. Use **Review** for conflicting evidence. You can search by sender and inspect earlier correspondence without importing an entire mailbox.

![Settings with the import window and Connect Gmail controls](images/settings.png)

## Troubleshooting

| Symptom | First check |
| --- | --- |
| Connect reports a configuration error | Verify the JSON is a web client, its project ID matches `GOOGLE_PROJECT`, and the key is exactly 32 bytes. |
| Wrong origin or redirect error | Confirm the browser hostname, port, redirect URI and trailing slash match exactly. |
| Sync fails immediately after consent | Check the Gmail API, the topic's project and Gmail's publish permission. |
| Sync works but notifications lag | Check the pull subscription, local ADC identity and subscription permissions. Try **Sync now**. |
| Downloads succeed but analysis stalls | Check all three model tags from the Django environment, worker logs and the analysis pause setting. |
| A record seems missing | Verify the workspace, date range, Gmail tracking decision and any competing records in Review. |

**Pause analysis** keeps sync active. **Pause sync** stops mailbox work. The optional `KAIRO_CLASSIFIER_FALLBACK=True` enables a second opinion for uncertain classifications after restart. It is disabled by default. The separate test sender used in historical experiments is outside this setup.
