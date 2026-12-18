#!/usr/bin/env bash
# A disposable offline database. No application processes or persistent volumes.
set -euo pipefail
: "${BACKUP_KEY_FILE:?Set BACKUP_KEY_FILE}"
: "${1:?Supply an encrypted dump}"
test -s "$BACKUP_KEY_FILE"
db=$(docker run -d --rm --network none --tmpfs /var/lib/postgresql/data \
    -e POSTGRES_HOST_AUTH_METHOD=trust postgres:17-bookworm)
trap 'docker stop -t 3 "$db" >/dev/null' EXIT
for _ in {1..60}; do
    if docker exec "$db" pg_isready -h 127.0.0.1 -U postgres >/dev/null; then break; fi
    sleep 1
done
gpg --batch --pinentry-mode loopback --passphrase-file "$BACKUP_KEY_FILE" --decrypt "$1" |
    docker exec -i "$db" pg_restore -U postgres -d postgres --exit-on-error --no-owner --no-acl
docker exec "$db" psql -U postgres -v ON_ERROR_STOP=1 -c \
    'SELECT (SELECT count(*) FROM accounts_user) AS users,
            (SELECT count(*) FROM work_job) AS jobs,
            (SELECT count(*) FROM work_commandreceipt) AS receipts,
            (SELECT count(*) FROM work_outbox) AS events'
