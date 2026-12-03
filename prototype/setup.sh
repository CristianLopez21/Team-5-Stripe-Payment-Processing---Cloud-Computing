#!/usr/bin/env bash
# Levanta el prototipo completo con un solo comando (dueño: P1).
#
#   ./setup.sh                      # emulador Floci (por defecto)
#   USE_EMULATOR=false ./setup.sh   # AWS real (AWS Academy); ver README
#
# Pasos: dependencias -> docker compose -> esquema SQL -> empaquetado -> terraform apply
#        -> .env.generated -> prueba de humo.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT"

USE_EMULATOR="${USE_EMULATOR:-true}"
FLOCI="http://localhost:4566"
export TF_VAR_use_emulator="$USE_EMULATOR"

# .env opcional (ver .env.example). docker compose y scripts/tf.sh también lo leen,
# así BD y Lambdas usan la misma contraseña también en `make deploy`.
if [[ -f .env ]]; then set -a; source .env; set +a; fi
if [[ "$USE_EMULATOR" != "true" ]]; then
  : "${TF_VAR_db_password:?en AWS real define TF_VAR_db_password}"
  export DB_PASSWORD="$TF_VAR_db_password"
fi

step() { printf '\n\033[1;36m▶ %s\033[0m\n' "$*"; }
ok()   { printf '  \033[32m✓\033[0m %s\n' "$*"; }
die()  { printf '  \033[31m✗ %s\033[0m\n' "$*" >&2; exit 1; }

# 1. Dependencias -------------------------------------------------------------
step "Verificando dependencias"
for cmd in docker curl zip python3; do
  command -v "$cmd" >/dev/null 2>&1 || die "falta '$cmd'"
done
docker info >/dev/null 2>&1 || die "Docker no está corriendo o tu usuario no tiene permiso (¿grupo docker?)"
docker compose version >/dev/null 2>&1 || die "falta el plugin 'docker compose' v2"
if command -v terraform >/dev/null 2>&1; then ok "terraform local"; else ok "terraform vía Docker (hashicorp/terraform)"; fi
if [[ "$USE_EMULATOR" != "true" ]]; then
  # Se valida aquí y no después de esperar ~10 min a que se cree RDS.
  command -v psql >/dev/null 2>&1 || die "falta 'psql' (cliente PostgreSQL): se usa para aplicar el esquema en RDS"
  [[ -n "${TF_VAR_lab_role_arn:-}" ]] || printf '  \033[33m! TF_VAR_lab_role_arn vacío: Terraform intentará crear roles IAM (el Learner Lab no lo permite)\033[0m\n'
  ok "psql (modo AWS real)"
fi
ok "docker, curl, zip, python3"

# 2. Entorno local ------------------------------------------------------------
if [[ "$USE_EMULATOR" == "true" ]]; then
  step "Levantando Floci, PostgreSQL y el receptor de webhooks"
  docker compose up -d --wait
  for _ in $(seq 1 60); do
    curl -sf "$FLOCI/_floci/health" >/dev/null && break
    sleep 1
  done
  curl -sf "$FLOCI/_floci/health" >/dev/null || die "Floci no respondió en $FLOCI"
  ok "Floci $(curl -s "$FLOCI/_floci/health" | python3 -c 'import sys,json;print(json.load(sys.stdin)["version"])') en $FLOCI"

  # Floci guarda todo en memoria: si se reinició, el estado de Terraform quedó obsoleto.
  if [[ -f infrastructure/terraform.tfstate ]] && \
     [[ "$(curl -s -o /dev/null -w '%{http_code}' "$FLOCI/restapis/t5api")" != "200" ]]; then
    rm -f infrastructure/terraform.tfstate infrastructure/terraform.tfstate.backup
    ok "Floci se reinició: se descartó el estado de Terraform obsoleto"
  fi

  step "Aplicando contracts/schema.sql"
  scripts/apply_schema.sh
fi

# 3. Empaquetado --------------------------------------------------------------
step "Empaquetando Lambdas (src/* -> build/*.zip)"
scripts/package_lambdas.sh

# 4. Infraestructura ----------------------------------------------------------
step "Aplicando Terraform (use_emulator=$USE_EMULATOR)"
scripts/tf.sh init -input=false -upgrade=false >/dev/null
scripts/tf.sh apply -auto-approve -input=false
ok "infraestructura aplicada"

if [[ "$USE_EMULATOR" != "true" ]]; then
  step "Aplicando contracts/schema.sql en RDS"
  USE_EMULATOR=false DB_HOST="$(scripts/tf.sh output -raw db_host)" scripts/apply_schema.sh
fi

# 5. Salidas para el cliente --------------------------------------------------
step "Escribiendo .env.generated"
API_BASE_URL="$(scripts/tf.sh output -raw api_base_url)"
QUEUE_EVENTS_URL="$(scripts/tf.sh output -raw queue_events_url)"
QUEUE_NOTIFICATIONS_URL="$(scripts/tf.sh output -raw queue_notifications_url)"
if [[ "$USE_EMULATOR" == "true" ]]; then
  # Las URLs internas usan el host 'floci' (red Docker); desde el host es localhost.
  QUEUE_EVENTS_URL="${QUEUE_EVENTS_URL/http:\/\/floci:4566/$FLOCI}"
  QUEUE_NOTIFICATIONS_URL="${QUEUE_NOTIFICATIONS_URL/http:\/\/floci:4566/$FLOCI}"
fi
{
  echo "# Generado por setup.sh — no editar a mano"
  echo "USE_EMULATOR=$USE_EMULATOR"
  echo "API_BASE_URL=$API_BASE_URL"
  echo "QUEUE_EVENTS_URL=$QUEUE_EVENTS_URL"
  echo "QUEUE_NOTIFICATIONS_URL=$QUEUE_NOTIFICATIONS_URL"
  echo "TABLE_WEBHOOK_DELIVERIES=t5-webhook-deliveries"
  if [[ "$USE_EMULATOR" == "true" ]]; then
    echo "AWS_ENDPOINT_URL=$FLOCI"
    echo "AWS_ACCESS_KEY_ID=test"
    echo "AWS_SECRET_ACCESS_KEY=test"
    echo "AWS_DEFAULT_REGION=us-east-1"
    echo "DB_HOST=localhost"
    echo "DB_PORT=5432"
    echo "DB_NAME=payments"
    echo "DB_USER=t5app"
    echo "DB_PASSWORD=${DB_PASSWORD:-t5localpass}"
  fi
} > .env.generated
ok ".env.generated"

# 6. Prueba de humo -----------------------------------------------------------
step "Prueba de humo: GET /v1/payments/pay_smoke (la primera llamada incluye el cold start)"
code="$(curl -s -o /tmp/t5-smoke.$$ -w '%{http_code}' --max-time 90 "$API_BASE_URL/v1/payments/pay_smoke" || true)"
# 2xx o 4xx = la API y payment-api responden (404 es válido para un pago inexistente).
# 5xx o 000 = algo falla (Lambda caída, BD caída -> 503, timeout -> 504).
if [[ "$code" =~ ^[24][0-9][0-9]$ ]]; then
  ok "API respondió HTTP $code: $(head -c 200 /tmp/t5-smoke.$$)"
else
  printf '  \033[33m! la API respondió HTTP %s; revisa los logs con: make logs FN=payment_api\033[0m\n' "$code"
fi
rm -f /tmp/t5-smoke.$$

printf '\n\033[1;32mListo.\033[0m API: %s\n' "$API_BASE_URL"
if [[ "$USE_EMULATOR" == "true" ]]; then
  echo "Siguiente: make demo   ·   make status   ·   consola web: $FLOCI/_floci/ui"
else
  echo "Siguiente: make demo   ·   consola: AWS Console (us-east-1) del Learner Lab"
fi
