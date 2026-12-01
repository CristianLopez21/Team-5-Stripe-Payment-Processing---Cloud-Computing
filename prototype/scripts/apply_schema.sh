#!/usr/bin/env bash
# Aplica contracts/schema.sql en PostgreSQL (dueño: P1). Es idempotente (CREATE ... IF NOT EXISTS).
#   Emulador (por defecto): ejecuta psql dentro del contenedor t5-postgres.
#   AWS real: USE_EMULATOR=false DB_HOST=<endpoint-rds> scripts/apply_schema.sh  (requiere psql local)
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SCHEMA="$ROOT/contracts/schema.sql"
DB_NAME="${DB_NAME:-payments}"
DB_USER="${DB_USER:-t5app}"
DB_PASSWORD="${DB_PASSWORD:-t5localpass}"

if [[ "${USE_EMULATOR:-true}" == "true" ]]; then
  docker exec -i -e PGOPTIONS="-c client_min_messages=warning" t5-postgres psql -q -v ON_ERROR_STOP=1 -U "$DB_USER" -d "$DB_NAME" < "$SCHEMA"
else
  : "${DB_HOST:?DB_HOST es obligatorio con USE_EMULATOR=false}"
  PGPASSWORD="$DB_PASSWORD" PGOPTIONS="-c client_min_messages=warning" psql -q -v ON_ERROR_STOP=1 -h "$DB_HOST" -U "$DB_USER" -d "$DB_NAME" -f "$SCHEMA"
fi

echo "✓ esquema aplicado ($(basename "$SCHEMA"))"
