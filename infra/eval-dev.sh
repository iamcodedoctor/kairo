#!/usr/bin/env bash
# Local evaluation only. No mailbox processes.
set -euo pipefail
cd "$(dirname "$0")/../backend"
unset KAIRO_MAIL_TEST_OWNER VITE_MAIL_TEST
export DJANGO_DEBUG=False VITE_EVALUATION=1
read -rp "Kairo username owning the synthetic batches: " KAIRO_USER
export KAIRO_USER
owner=$(uv run --frozen python manage.py shell --verbosity 0 -c '
import os
from pathlib import Path
from django.conf import settings
from kairo.accounts.models import User
from kairo.intelligence.evaluation.dataset import load
owner = User.objects.get(username=os.environ["KAIRO_USER"], is_active=True)
load(Path(settings.MAIL_TEST_DIR)/str(owner.pk))
print(owner.pk)
')
unset KAIRO_USER
export KAIRO_EVAL_OWNER="$owner"
.venv/bin/python manage.py runserver 127.0.0.1:8001 --noreload &
api=$!
(cd ../frontend && exec node node_modules/vite/bin/vite.js --host 127.0.0.1 --port 5174 --strictPort) &
ui=$!
trap 'kill "$api" "$ui" 2>/dev/null || true; wait || true' EXIT
echo 'Open http://localhost:5174/evaluation'
wait -n
