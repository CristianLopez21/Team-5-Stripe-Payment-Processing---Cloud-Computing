#!/usr/bin/env bash
# Escenario B: una Availability Zone deja de estar disponible (dueño: P1).
#
# Una AZ no se puede emular en local, así que se modela como la pérdida de todo lo que vive en "AZ-a":
#   - las instancias Lambda calientes (docker kill de los contenedores floci-aws-t5-*),
#   - el writer de PostgreSQL (docker stop t5-postgres) durante DOWN_S segundos, que representan
#     la promoción del standby/réplica en otra AZ (Aurora Multi-AZ: < 30 s según NFR-06 en la D3).
# SQS y DynamoDB son servicios regionales (replican en 3 AZ) y siguen disponibles: el script lo verifica.
#
# Mientras tanto, una sonda hace peticiones a la API y registra código HTTP y latencia en un CSV.
#
# Variables:
#   DOWN_S=30          segundos que el writer de BD está caído (simula el failover)
#   PRE_S=10           segundos de línea base antes de la falla
#   POST_S=40          segundos de observación después de restaurar la BD
#   RATE=2             peticiones por segundo de la sonda
#   PROBE_PATH=/v1/payments/pay_chaos_probe   ruta GET de la sonda (404 cuenta como respuesta válida)
#   AZ_INCLUDES_DB=true  false = solo caen las instancias de cómputo (writer en la AZ sana)
#   EVIDENCE_DIR=../delivery_4/evidence/chaos-b
set -euo pipefail
# Números con punto decimal en todo el script: curl siempre lo usa, pero printf de bash y gawk siguen
# el locale (p. ej. es_CO usa coma) y printf aborta con "número no válido". LC_ALL anularía LC_NUMERIC.
unset LC_ALL
export LC_NUMERIC=C

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
[[ -f .env.generated ]] || { echo "✗ falta .env.generated: ejecuta ./setup.sh primero" >&2; exit 1; }
set -a; source .env.generated; set +a

DOWN_S="${DOWN_S:-30}"
PRE_S="${PRE_S:-10}"
POST_S="${POST_S:-40}"
RATE="${RATE:-2}"
PROBE_PATH="${PROBE_PATH:-/v1/payments/pay_chaos_probe}"
AZ_INCLUDES_DB="${AZ_INCLUDES_DB:-true}"
RUN_ID="$(date +%Y%m%d-%H%M%S)"
OUT="${EVIDENCE_DIR:-$ROOT/../delivery_4/evidence/chaos-b}/$RUN_ID"
mkdir -p "$OUT"
CSV="$OUT/probe.csv"
EVENTS="$OUT/events.log"
ENDPOINT="${AWS_ENDPOINT_URL:-http://localhost:4566}"

# Milisegundos desde epoch. GNU date soporta %3N; BSD/macOS no (imprime "3N"), así que se usa Python.
if [[ "$(date +%3N)" =~ ^[0-9]{3}$ ]]; then
  now_ms() { date +%s%3N; }
else
  now_ms() { python3 -c 'import time; print(int(time.time() * 1000))'; }
fi
T0="$(now_ms)"
event() { local t=$(( $(now_ms) - T0 )); printf '[t=%6.1fs] %s\n' "$(awk "BEGIN{print $t/1000}")" "$*" | tee -a "$EVENTS"; }

regional_check() {
  # ¿Responden los servicios regionales? (no tocan colas ni tablas de negocio)
  local sqs ddb
  sqs="$(curl -s -o /dev/null -w '%{http_code}' -X POST "$ENDPOINT/" \
        -H 'Content-Type: application/x-amz-json-1.0' -H 'X-Amz-Target: AmazonSQS.GetQueueAttributes' \
        -d "{\"QueueUrl\":\"$QUEUE_EVENTS_URL\",\"AttributeNames\":[\"ApproximateNumberOfMessages\"]}")"
  ddb="$(curl -s -o /dev/null -w '%{http_code}' -X POST "$ENDPOINT/" \
        -H 'Content-Type: application/x-amz-json-1.0' -H 'X-Amz-Target: DynamoDB_20120810.DescribeTable' \
        -d '{"TableName":"t5-idempotency"}')"
  event "servicios regionales: SQS HTTP $sqs, DynamoDB HTTP $ddb"
}

PROBE_TIMEOUT_S=10

probe_loop() {
  local interval; interval="$(awk "BEGIN{print 1/$RATE}")"
  echo "t_ms,http_code,latency_ms" > "$CSV"
  # Al recibir TERM deja de lanzar sondas y espera a las que siguen en vuelo,
  # para que ninguna escriba en el CSV después de que se calcule el resumen.
  local stop=0
  trap 'stop=1' TERM
  while (( ! stop )); do
    (
      start="$(now_ms)"
      read -r code lat < <(curl -s -o /dev/null --max-time "$PROBE_TIMEOUT_S" -w '%{http_code} %{time_total}\n' "$API_BASE_URL$PROBE_PATH" || echo "000 0")
      printf '%d,%s,%.0f\n' "$(( start - T0 ))" "$code" "$(awk "BEGIN{print $lat*1000}")" >> "$CSV"
    ) &
    sleep "$interval" || true
  done
  wait
}

stop_probe() {
  [[ -n "${PROBE_PID:-}" ]] || return 0
  kill -TERM "$PROBE_PID" 2>/dev/null || true
  wait "$PROBE_PID" 2>/dev/null || true
  PROBE_PID=""
}

cleanup() {
  stop_probe
  docker start t5-postgres >/dev/null 2>&1 || true
}
trap cleanup EXIT

echo "Escenario B — caída de AZ-a   (evidencia en $OUT)"
event "inicio: sonda a ${RATE} req/s sobre GET $PROBE_PATH"
curl -s -o /dev/null --max-time 90 "$API_BASE_URL$PROBE_PATH" || true   # calienta una instancia
probe_loop & PROBE_PID=$!
sleep "$PRE_S"

regional_check
victims="$(docker ps -q --filter 'name=floci-aws-t5-')"
event "FALLA AZ-a: se matan $(echo "$victims" | grep -c . || true) instancias Lambda calientes"
[[ -n "$victims" ]] && docker kill $victims >/dev/null
KILL_MS=$(( $(now_ms) - T0 ))
DB_DOWN_MS=-1
DB_BACK_MS=-1
if [[ "$AZ_INCLUDES_DB" == "true" ]]; then
  docker stop -t 0 t5-postgres >/dev/null
  DB_DOWN_MS=$(( $(now_ms) - T0 ))
  event "FALLA AZ-a: writer de PostgreSQL detenido (simula failover de ${DOWN_S}s hacia otra AZ)"
fi

regional_check   # durante la falla: SQS y DynamoDB deben seguir respondiendo

if [[ "$AZ_INCLUDES_DB" == "true" ]]; then
  # Duerme solo lo que falta para completar DOWN_S desde que se detuvo la BD.
  remaining_ms=$(( DOWN_S * 1000 - ($(now_ms) - T0 - DB_DOWN_MS) ))
  (( remaining_ms > 0 )) && sleep "$(awk "BEGIN{print $remaining_ms/1000}")"
  docker start t5-postgres >/dev/null
  until docker exec t5-postgres pg_isready -q -U t5app -d payments 2>/dev/null; do sleep 0.2; done
  DB_BACK_MS=$(( $(now_ms) - T0 ))
  event "RECUPERACIÓN: PostgreSQL disponible de nuevo (standby promovido)"
fi
PHASE_END_MS=$(( DB_BACK_MS >= 0 ? DB_BACK_MS : $(now_ms) - T0 ))

sleep "$POST_S"
stop_probe
event "fin de la observación"

# Resumen ---------------------------------------------------------------------
python3 - "$CSV" "$KILL_MS" "$PHASE_END_MS" "$DB_DOWN_MS" "$DB_BACK_MS" "$OUT/summary.txt" <<'PY'
import csv, sys
path = sys.argv[1]
kill_ms, phase_end_ms, db_down_ms, db_back_ms = map(int, sys.argv[2:6])
out = sys.argv[6]
rows = sorted((int(r["t_ms"]), r["http_code"], int(r["latency_ms"])) for r in csv.DictReader(open(path)))
ok = lambda c: c not in ("000",) and not c.startswith("5")
def p95(xs): return sorted(xs)[max(0, int(len(xs) * 0.95) - 1)] if xs else 0
before = [r for r in rows if r[0] < kill_ms]
during = [r for r in rows if kill_ms <= r[0] < phase_end_ms]
after = [r for r in rows if r[0] >= phase_end_ms]
first_ok_after_kill = next((r for r in rows if r[0] >= kill_ms and ok(r[1])), None)
fails = [r for r in rows if not ok(r[1])]
lines = [
    "Escenario B — resumen [Medido en el prototipo local]",
    f"peticiones totales: {len(rows)}   fallidas (5xx/timeout): {len(fails)}",
    f"línea base   : {len(before)} req, p95 {p95([r[2] for r in before])} ms",
    f"durante falla: {len(during)} req, fallidas {sum(not ok(r[1]) for r in during)}, p95 {p95([r[2] for r in during])} ms",
    f"después      : {len(after)} req, fallidas {sum(not ok(r[1]) for r in after)}, p95 {p95([r[2] for r in after])} ms",
    "primera respuesta válida tras la falla: " + (
        f"{(first_ok_after_kill[0] - kill_ms) / 1000:.1f} s después (nueva instancia Lambda, incluye cold start)"
        if first_ok_after_kill else "ninguna"),
    (f"ventana de BD caída: {(db_back_ms - db_down_ms) / 1000:.1f} s (incluye el arranque de PostgreSQL)"
     if db_down_ms >= 0 else "BD: no se detuvo (AZ_INCLUDES_DB=false, writer en una AZ sana)"),
    "códigos: " + ", ".join(f"{c}={sum(1 for r in rows if r[1] == c)}" for c in sorted({r[1] for r in rows})),
]
open(out, "w").write("\n".join(lines) + "\n")
print("\n" + "\n".join(lines))
PY
echo -e "\nArchivos: $CSV  $EVENTS  $OUT/summary.txt"
