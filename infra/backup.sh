#!/usr/bin/env bash
# Run from the repository root. Supply a separate high-entropy key file.
set -euo pipefail
umask 077
: "${BACKUP_KEY_FILE:?Set BACKUP_KEY_FILE}"
: "${1:?Supply the destination .gpg path}"
test -s "$BACKUP_KEY_FILE"
temp=$(mktemp "$1.tmp.XXXXXXXX")
trap 'rm -f "$temp"' EXIT
docker compose --env-file "${STACK_ENV:-.env.stack}" -f compose.stack.yaml exec -T db \
    sh -ec 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc --no-acl' |
    gpg --batch --pinentry-mode loopback --passphrase-file "$BACKUP_KEY_FILE" \
        --symmetric --cipher-algo AES256 --output - > "$temp"
ln "$temp" "$1"
