#!/usr/bin/env bash
# Scenario B: an Availability Zone becomes unavailable (owner: P1).
#
# An AZ cannot be emulated locally, so it is modeled as the loss of everything that lives in "AZ-a":
#   - the warm Lambda instances (docker kill of the floci-aws-t5-* containers),
#   - the PostgreSQL writer (docker stop t5-postgres) for DOWN_S seconds, which represent
#     the promotion of the standby/replica in another AZ (Aurora Multi-AZ: < 30 s per NFR-06 in D3).
# SQS and DynamoDB are regional services (replicated across 3 AZs) and stay available: the script verifies it.
#
# Meanwhile, a probe sends requests to the API and records HTTP status and latency in a CSV.
#
# Variables:
#   DOWN_S=30          seconds the DB writer is down (simulates the failover)
#   PRE_S=10           seconds of baseline before the failure
#   POST_S=40          seconds of observation after the DB is restored
#   RATE=2             probe requests per second
#   PROBE_PATH=/v1/payments/pay_chaos_probe   GET path for the probe (404 counts as a valid response)
#   AZ_INCLUDES_DB=true  false = only the compute instances go down (writer in the healthy AZ)
#   EVIDENCE_DIR=../delivery_4/evidence/chaos-b
set -euo pipefail
# Use a decimal point for numbers throughout the script: curl always does, but bash printf and gawk follow
# the locale (e.g. es_CO uses a comma) and printf aborts with "invalid number". LC_ALL would override LC_NUMERIC.
unset LC_ALL
export LC_NUMERIC=C

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
[[ -f .env.generated ]] || { echo "✗ .env.generated is missing: run ./setup.sh first" >&2; exit 1; }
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

# Milliseconds since epoch. GNU date supports %3N; BSD/macOS does not (it prints "3N"), so Python is used.
if [[ "$(date +%3N)" =~ ^[0-9]{3}$ ]]; then
  now_ms() { date +%s%3N; }
else
  now_ms() { python3 -c 'import time; print(int(time.time() * 1000))'; }
fi
T0="$(now_ms)"
event() { local t=$(( $(now_ms) - T0 )); printf '[t=%6.1fs] %s\n' "$(awk "BEGIN{print $t/1000}")" "$*" | tee -a "$EVENTS"; }

regional_check() {
  # Are the regional services responding? (does not touch business queues or tables)
  local sqs ddb
  sqs="$(curl -s -o /dev/null -w '%{http_code}' -X POST "$ENDPOINT/" \
        -H 'Content-Type: application/x-amz-json-1.0' -H 'X-Amz-Target: AmazonSQS.GetQueueAttributes' \
        -d "{\"QueueUrl\":\"$QUEUE_EVENTS_URL\",\"AttributeNames\":[\"ApproximateNumberOfMessages\"]}")"
  ddb="$(curl -s -o /dev/null -w '%{http_code}' -X POST "$ENDPOINT/" \
        -H 'Content-Type: application/x-amz-json-1.0' -H 'X-Amz-Target: DynamoDB_20120810.DescribeTable' \
        -d '{"TableName":"t5-idempotency"}')"
  event "regional services: SQS HTTP $sqs, DynamoDB HTTP $ddb"
}

PROBE_TIMEOUT_S=10

probe_loop() {
  local interval; interval="$(awk "BEGIN{print 1/$RATE}")"
  echo "t_ms,http_code,latency_ms" > "$CSV"
  # On TERM, stop launching probes and wait for the ones still in flight,
  # so none of them writes to the CSV after the summary is computed.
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

echo "Scenario B — AZ-a outage   (evidence in $OUT)"
event "start: probing at ${RATE} req/s on GET $PROBE_PATH"
curl -s -o /dev/null --max-time 90 "$API_BASE_URL$PROBE_PATH" || true   # warms up an instance
probe_loop & PROBE_PID=$!
sleep "$PRE_S"

regional_check
victims="$(docker ps -q --filter 'name=floci-aws-t5-')"
event "AZ-a FAILURE: killing $(echo "$victims" | grep -c . || true) warm Lambda instances"
[[ -n "$victims" ]] && docker kill $victims >/dev/null
KILL_MS=$(( $(now_ms) - T0 ))
DB_DOWN_MS=-1
DB_BACK_MS=-1
if [[ "$AZ_INCLUDES_DB" == "true" ]]; then
  docker stop -t 0 t5-postgres >/dev/null
  DB_DOWN_MS=$(( $(now_ms) - T0 ))
  event "AZ-a FAILURE: PostgreSQL writer stopped (simulates a ${DOWN_S}s failover to another AZ)"
fi

regional_check   # during the failure: SQS and DynamoDB must keep responding

if [[ "$AZ_INCLUDES_DB" == "true" ]]; then
  # Sleep only for the time remaining to complete DOWN_S since the DB was stopped.
  remaining_ms=$(( DOWN_S * 1000 - ($(now_ms) - T0 - DB_DOWN_MS) ))
  (( remaining_ms > 0 )) && sleep "$(awk "BEGIN{print $remaining_ms/1000}")"
  docker start t5-postgres >/dev/null
  until docker exec t5-postgres pg_isready -q -U t5app -d payments 2>/dev/null; do sleep 0.2; done
  DB_BACK_MS=$(( $(now_ms) - T0 ))
  event "RECOVERY: PostgreSQL available again (standby promoted)"
fi
PHASE_END_MS=$(( DB_BACK_MS >= 0 ? DB_BACK_MS : $(now_ms) - T0 ))

sleep "$POST_S"
stop_probe
event "end of observation"

# Summary ---------------------------------------------------------------------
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
    "Scenario B — summary [Measured on the local prototype]",
    f"total requests: {len(rows)}   failed (5xx/timeout): {len(fails)}",
    f"baseline     : {len(before)} req, p95 {p95([r[2] for r in before])} ms",
    f"during outage: {len(during)} req, failed {sum(not ok(r[1]) for r in during)}, p95 {p95([r[2] for r in during])} ms",
    f"after        : {len(after)} req, failed {sum(not ok(r[1]) for r in after)}, p95 {p95([r[2] for r in after])} ms",
    "first valid response after the failure: " + (
        f"{(first_ok_after_kill[0] - kill_ms) / 1000:.1f} s later (new Lambda instance, includes cold start)"
        if first_ok_after_kill else "none"),
    (f"DB outage window: {(db_back_ms - db_down_ms) / 1000:.1f} s (includes PostgreSQL startup)"
     if db_down_ms >= 0 else "DB: not stopped (AZ_INCLUDES_DB=false, writer in a healthy AZ)"),
    "status codes: " + ", ".join(f"{c}={sum(1 for r in rows if r[1] == c)}" for c in sorted({r[1] for r in rows})),
]
open(out, "w").write("\n".join(lines) + "\n")
print("\n" + "\n".join(lines))
PY
echo -e "\nFiles: $CSV  $EVENTS  $OUT/summary.txt"
