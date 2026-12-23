#!/usr/bin/env bash
# Local development, only with a dedicated authorized test mailbox.
set -euo pipefail
cd "$(dirname "$0")/../backend"
export KAIRO_AUTO_WORKERS=False DJANGO_DEBUG=False GOOGLE_ORIGIN=http://localhost:5173
read -rp "Kairo username for this worker (not your Google login): " KAIRO_USER
export KAIRO_USER
uv run --frozen python manage.py check --database default
python=.venv/bin/python
owner=$("$python" manage.py shell --verbosity 0 -c '
import os
from kairo.accounts.models import User
from kairo.mailbox.google import config
config()
print(User.objects.get(username=os.environ["KAIRO_USER"], is_active=True).pk)
')
unset KAIRO_USER KAIRO_MAIL_TEST_OWNER VITE_MAIL_TEST VITE_FOLLOWUPS VITE_SHADOW
export KAIRO_SHADOW_OWNER=""
export KAIRO_FOLLOWUP_TEST=False
if [[ ${1:-} == --followups ]]; then
    export KAIRO_MAIL_TEST_OWNER="$owner" VITE_MAIL_TEST=1 VITE_FOLLOWUPS=1 KAIRO_FOLLOWUP_TEST=True
fi
if [[ ${1:-} == --shadow || ${1:-} == --preview ]]; then
    export KAIRO_SHADOW_OWNER="$owner" VITE_SHADOW=1
fi
if [[ ${1:-} == --preview ]]; then
    export KAIRO_FOLLOWUP_TEST=True VITE_FOLLOWUPS=1
fi
if [[ ${1:-} == --mailbox-test ]]; then
    export KAIRO_MAIL_TEST_OWNER="$owner" VITE_MAIL_TEST=1
fi
if [[ ${1:-} == --sync-only ]]; then
    exec "$python" manage.py runworker --queue sync --owner "$owner"
fi
pids=()
stop() {
    for pid in "${pids[@]}"; do kill -TERM "$pid" 2>/dev/null || true; done
    wait || true
}
trap stop EXIT
trap 'exit 130' INT TERM
"$python" manage.py runserver 127.0.0.1:8000 --noreload &
pids+=("$!")
(cd ../frontend && exec node node_modules/vite/bin/vite.js --host 127.0.0.1 --port 5173 --strictPort) &
pids+=("$!")
"$python" manage.py runworker --queue sync --owner "$owner" &
pids+=("$!")
"$python" manage.py runscheduler --owner "$owner" &
pids+=("$!")
"$python" manage.py runsubscriber --owner "$owner" &
pids+=("$!")
if [[ -n ${KAIRO_MAIL_TEST_OWNER:-} ]]; then
    "$python" manage.py runmailtest &
    pids+=("$!")
    if [[ $KAIRO_FOLLOWUP_TEST == True ]]; then
        "$python" manage.py scorefollowups &
        pids+=("$!")
    fi
    echo "Sender controls at http://localhost:5173/mailbox-test"
fi
if [[ -n $KAIRO_SHADOW_OWNER ]]; then
    "$python" manage.py runworker --queue interpretation --owner "$owner" &
    pids+=("$!")
    echo "Read-only AI preview at http://localhost:5173/gmail-preview"
fi
echo "Use http://localhost:5173/settings and the same Kairo login. Ctrl+C stops the local stack."
wait -n
