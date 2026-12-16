#!/usr/bin/env bash
set -euo pipefail
psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB" <<'SQL'
\getenv secret RUNTIME_PASSWORD
CREATE ROLE kairo_runtime LOGIN PASSWORD :'secret' NOSUPERUSER NOBYPASSRLS;
SQL
