#!/usr/bin/env bash

set -euo pipefail

psql -v ON_ERROR_STOP=1 \
    --username "$POSTGRES_USER" \
    --dbname "$POSTGRES_DB" \
    --set=app_user="$DB_USER" \
    --set=app_password="$DB_PASSWORD" \
    --set=database_name="$POSTGRES_DB" <<'EOSQL'

CREATE ROLE :"app_user"
    WITH LOGIN
    PASSWORD :'app_password';

GRANT CONNECT ON DATABASE :"database_name"
    TO :"app_user";

GRANT USAGE, CREATE ON SCHEMA public
    TO :"app_user";

EOSQL