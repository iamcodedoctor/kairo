# Local setup and operation

[Deploy and test a live Gmail account](DEPLOYMENT.md) · [First installation](../README.md#run-the-demo) · [Gmail](GMAIL.md) · [Screenshot tour](TOUR.md)

## Choose a setup

| Goal | Run | Requires |
| --- | --- | --- |
| Explore the product | [Synthetic demo](../README.md#run-the-demo) | PostgreSQL, Django and Vite |
| Track applications manually | Same local servers, skip the demo command | A local Kairo account |
| Analyze a test inbox | Local servers plus [Gmail setup](GMAIL.md) | Google Cloud, Gmail consent and local Ollama |
| Try a packaged local deployment | [HTTPS Compose stack](#local-https-stack) | Docker Compose, separate credentials and a local certificate |

The simplest setup uses Docker only for PostgreSQL. On WSL 2, run Git, uv, Node, npm and Docker commands inside the same Linux distribution. Keep the checkout under the Linux home directory. Open the web app in your Windows browser.

## Configuration

The [development template](../.env.example) lives at the repository root. The [quick start](../README.md#run-the-demo) creates a private `.env` from it. Check the following values if configuring it manually.

| Variable | Purpose |
| --- | --- |
| `POSTGRES_DB`, `DB_NAME` | Use the same database name in Compose and Django. |
| `POSTGRES_USER`, `POSTGRES_PASSWORD` | PostgreSQL bootstrap administrator. |
| `DB_USER`, `DB_PASSWORD` | Separate application role created by the initialization script. |
| `DB_HOST`, `DB_PORT` | Defaults to `127.0.0.1` and `5432`. Change the port in one place if occupied. |
| `DJANGO_SECRET_KEY` | Keep stable across restarts. Generate it separately from both passwords. |
| `DJANGO_DEBUG` | Set to `False` for Gmail. Automatic workers also disable debug mode. |
| `KAIRO_AUTO_WORKERS` | Defaults to `True` in ordinary local development. Set to `False` only if managing workers separately. |
| `KAIRO_SIGNUP_ENABLED` | Defaults to `True` in development. Set to `False` to close registration after account creation. |

Use `openssl rand -hex 40` separately for each password and secret. Keep `.env` and the entire `secrets/` directory private. PostgreSQL initialization runs on the first start of an empty volume. Editing a password in the file does not rotate an existing database role.

## Restart a configured checkout

Run each command block in a separate terminal from the repository root.

```bash
docker compose up -d --wait db
cd backend
uv sync --frozen
uv run --frozen python manage.py migrate
uv run --frozen python manage.py runserver 127.0.0.1:8000
```

```bash
cd frontend
npm run dev
```

Use `npm ci` first on a new checkout or after the lockfile changes. Open [localhost:5173](http://localhost:5173/). Vite proxies `/api/` to Django. The API readiness check is [available through the same proxy](http://localhost:5173/api/v1/ready/).

On a fresh installation, create a standard account at [Sign up](http://localhost:5173/signup). The development tracker does not require an administrator account. To populate demo data for an existing user, run the following from `backend/`, substituting that username.

```bash
uv run --frozen python manage.py timeline_demo demo --extended --commitments
```

The demo creates a disconnected synthetic mailbox and persistent examples. Reruns preserve the original dates, edits and corrections. Switch workspaces in the top bar to see personal applications.

## Local HTTPS stack

This optional configuration builds React assets and serves them through Caddy with a Django API and a separate PostgreSQL volume. Use it for the manual tracker and local deployment practice. The automatic development supervisor is absent here. Use the standard development setup for the documented Gmail walkthrough.

Start in the repository root. Create a new stack environment only once.

```bash
if [ ! -e .env.stack ]; then
  (umask 077
   sed -e "s/^POSTGRES_PASSWORD=$/POSTGRES_PASSWORD=$(openssl rand -hex 40)/" \
       -e "s/^DB_PASSWORD=$/DB_PASSWORD=$(openssl rand -hex 40)/" \
       -e "s/^RUNTIME_PASSWORD=$/RUNTIME_PASSWORD=$(openssl rand -hex 40)/" \
       -e "s/^DJANGO_SECRET_KEY=$/DJANGO_SECRET_KEY=$(openssl rand -hex 40)/" \
       .env.stack.example > .env.stack)
fi
stack() { docker compose --env-file .env.stack -f compose.stack.yaml "$@"; }
stack up -d --build
stack ps
stack run --rm --no-deps migrate python manage.py createsuperuser
```

Open [https://localhost:8443](https://localhost:8443). Caddy signs the certificate with its own local CA. To verify readiness without changing system trust, run

```bash
stack cp web:/data/caddy/pki/authorities/local/root.crt /tmp/kairo-ca.crt
curl --cacert /tmp/kairo-ca.crt https://localhost:8443/api/v1/ready/
```

Use `stack down` to stop the stack and keep the database. Define the shell function again in a new terminal. The local stack is a deployment example. Keep it bound to localhost.

## Troubleshooting

| Symptom | Check |
| --- | --- |
| Docker is unavailable in WSL | Run `docker info` and `docker compose version` in the same distribution. Verify the Docker engine is running. |
| PostgreSQL fails to start | Run `docker compose ps` and `docker compose logs db`. Check for an occupied host port or a credential mismatch. |
| Vite opens on another port | Free port 5173 and restart Vite before connecting Google. |
| Sign-in works but the list is empty | Check the workspace selector, then verify that the demo command used the signed-in username. |
| Sync succeeds but cards are missing | Inspect Gmail tracking, the import dates and model availability in the [Gmail guide](GMAIL.md#troubleshooting). |

Stopping or replacing a database container preserves its named volume. Removing the volume erases accounts, application history, settings and local Gmail grants. Back up anything you intend to keep before a reset.

## Verification

Run these checks without connecting Gmail.

```bash
(cd backend && uv run --frozen ruff check . && uv run --frozen ruff format --check .)
(cd frontend && npm ci && npm run lint && npm run build)
```

For the broader regression run, execute [`./infra/check.sh`](../infra/check.sh) from the repository root with Docker running. It builds containers, uses an isolated Compose project for database tests and exercises worker recovery. It also installs locked dependencies and builds the web client. Its cleanup removes the temporary project and volumes.
