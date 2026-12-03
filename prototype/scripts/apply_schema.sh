#!/usr/bin/env bash
# Applies contracts/schema.sql to PostgreSQL (owner: P1). It is idempotent (CREATE ... IF NOT EXISTS).
#   Emulator (default): runs psql inside the t5-postgres container.
#   Real AWS: USE_EMULATOR=false DB_HOST=<rds-endpoint> scripts/apply_schema.sh  (requires local psql)
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SCHEMA="$ROOT/contracts/schema.sql"
DB_NAME="${DB_NAME:-payments}"
DB_USER="${DB_USER:-t5app}"
DB_PASSWORD="${DB_PASSWORD:-t5localpass}"

if [[ "${USE_EMULATOR:-true}" == "true" ]]; then
  docker exec -i -e PGOPTIONS="-c client_min_messages=warning" t5-postgres psql -q -v ON_ERROR_STOP=1 -U "$DB_USER" -d "$DB_NAME" < "$SCHEMA"
else
  : "${DB_HOST:?DB_HOST is required with USE_EMULATOR=false}"
  PGPASSWORD="$DB_PASSWORD" PGOPTIONS="-c client_min_messages=warning" psql -q -v ON_ERROR_STOP=1 -h "$DB_HOST" -U "$DB_USER" -d "$DB_NAME" -f "$SCHEMA"
fi

echo "✓ schema applied ($(basename "$SCHEMA"))"
