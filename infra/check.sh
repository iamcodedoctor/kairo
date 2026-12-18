#!/usr/bin/env bash
# Local regression gate. All database writes go to a new temporary Compose project.
set -euo pipefail
cd "$(dirname "$0")/.."
(
    cd backend
    uv sync --frozen
    uv run --frozen ruff check .
    uv run --frozen ruff format --check .
)
(
    cd frontend
    npm ci --no-audit --no-fund
    npm run lint
    npm run build
)
project="kairo-check-$(openssl rand -hex 8)"
export POSTGRES_DB=kairo_check POSTGRES_USER=kairo_admin DB_USER=kairo_migrator KAIRO_HOST=localhost
for name in DJANGO_SECRET_KEY POSTGRES_PASSWORD DB_PASSWORD RUNTIME_PASSWORD; do
    printf -v "$name" '%s' "$(openssl rand -hex 40)"
    export "$name"
done
stack() { docker compose --env-file /dev/null -p "$project" -f compose.stack.yaml "$@"; }
trap 'stack down --volumes --remove-orphans --rmi local' EXIT
stack up -d --wait db
stack build migrate api
stack run --rm --no-deps -T migrate
stack run --rm --no-deps -T migrate python manage.py makemigrations --check --dry-run
stack exec -T db createdb -U kairo_admin -O kairo_migrator test_kairo_check
stack run --rm --no-deps -T migrate python manage.py test kairo.accounts kairo.applications kairo.work kairo.mailbox kairo.intelligence --keepdb
stack run --rm --no-deps -T migrate python manage.py shell -c '
from kairo.accounts.models import User
for name in ("test_one", "test_two"):
    User.objects.create_user(name)
'
stack run --rm --no-deps -T api python manage.py shell < infra/worker_crash.py
stack run --rm --no-deps -T api python manage.py shell < infra/mailbox_smoke.py
