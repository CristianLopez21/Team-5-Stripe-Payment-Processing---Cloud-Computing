#!/usr/bin/env bash
# Scenario A: terminate one warm payment API Lambda container during live traffic.
set -euo pipefail
unset LC_ALL
export LC_NUMERIC=C

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
[[ -f .env.generated ]] || { echo "Missing .env.generated; run ./setup.sh first" >&2; exit 1; }
set -a
source .env.generated
set +a

PRE_S="${PRE_S:-10}"
POST_S="${POST_S:-30}"
RATE="${RATE:-4}"
PAYMENT_TOKEN="${PAYMENT_TOKEN:-tok_bank_timeout}"
RUN_ID="$(date +%Y%m%d-%H%M%S)"
SELLER_ID="sel_chaos_$RUN_ID"
OUT="${EVIDENCE_DIR:-$ROOT/../delivery_4/evidence/chaos-a}/$RUN_ID"
mkdir -p "$OUT"
CSV="$OUT/requests.csv"
EVENTS="$OUT/events.log"
T0_MS="$(python3 -c 'import time; print(int(time.time() * 1000))')"

now_ms() { python3 -c 'import time; print(int(time.time() * 1000))'; }
event() {
  local elapsed_ms
  elapsed_ms=$(( $(now_ms) - T0_MS ))
  printf '[t=%6.1fs] %s\n' "$(awk "BEGIN{print $elapsed_ms/1000}")" "$*" | tee -a "$EVENTS"
}

cleanup() {
  if [[ -n "${LOAD_PID:-}" ]]; then
    kill -TERM "$LOAD_PID" 2>/dev/null || true
    wait "$LOAD_PID" 2>/dev/null || true
    LOAD_PID=""
  fi
}
trap cleanup EXIT

curl -s -o /dev/null --max-time 90 "$API_BASE_URL/v1/payments/pay_chaos_probe" || true
container_id="$(
  docker ps --format '{{.ID}} {{.Names}}' |
    awk '$2 ~ /payment-api/ { print $1; exit }'
)"
[[ -n "$container_id" ]] || {
  echo "No warm payment-api container found; invoke the API and retry." >&2
  exit 1
}

cat > "$CSV" <<'CSV_HEADER'
epoch_ms,idempotency_key,http_code,attempts,latency_ms,payment_id
CSV_HEADER

python3 - "$API_BASE_URL" "$CSV" "$RATE" "$PAYMENT_TOKEN" "$SELLER_ID" <<'PY' &
import concurrent.futures
import json
import signal
import sys
import threading
import time
import urllib.error
import urllib.request
import uuid

api_base, csv_path, rate, token, seller_id = (
    sys.argv[1], sys.argv[2], float(sys.argv[3]), sys.argv[4], sys.argv[5]
)
if rate <= 0:
    raise SystemExit("RATE must be positive")

stop = threading.Event()
write_lock = threading.Lock()


def stop_load(_signum, _frame):
    stop.set()


signal.signal(signal.SIGTERM, stop_load)


def request_payment():
    key = str(uuid.uuid4())
    body = json.dumps({
        "seller_id": seller_id,
        "amount_minor": 2500,
        "currency": "USD",
        "payment_method": {"token": token},
    }).encode()
    started = time.monotonic()
    code = 0
    attempts = 0
    payment_id = ""
    for attempts in range(1, 5):
        retry_after = 0.1
        req = urllib.request.Request(
            api_base + "/v1/payments",
            data=body,
            headers={
                "Content-Type": "application/json",
                "Idempotency-Key": key,
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=15) as response:
                code = response.status
                result = json.loads(response.read() or b"{}")
        except urllib.error.HTTPError as error:
            code = error.code
            retry_after = error.headers.get("Retry-After", "1")
            try:
                result = json.loads(error.read() or b"{}")
            except json.JSONDecodeError:
                result = {}
        except (urllib.error.URLError, TimeoutError, OSError):
            code, result = 0, {}
        payment_id = result.get("payment_id", "")
        retry_in_progress = (
            code == 409
            and result.get("error", {}).get("message") == "request in progress"
        )
        if code != 0 and code < 500 and not retry_in_progress:
            break
        if attempts < 4:
            try:
                delay = float(retry_after)
            except (TypeError, ValueError):
                delay = 1.0
            time.sleep(max(0.1, min(delay, 30.0)))

    elapsed_ms = round((time.monotonic() - started) * 1000)
    row = (
        f"{int(time.time() * 1000)},{key},{code},{attempts},"
        f"{elapsed_ms},{payment_id}\n"
    )
    with write_lock, open(csv_path, "a", encoding="utf-8") as output:
        output.write(row)


with concurrent.futures.ThreadPoolExecutor(max_workers=max(2, int(rate * 2))) as pool:
    pending = set()
    interval = 1.0 / rate
    next_request = time.monotonic()
    while not stop.is_set():
        pending = {future for future in pending if not future.done()}
        if time.monotonic() >= next_request:
            pending.add(pool.submit(request_payment))
            next_request += interval
        else:
            stop.wait(min(0.05, next_request - time.monotonic()))
    concurrent.futures.wait(pending)
PY
LOAD_PID=$!

event "Load started at $RATE requests/second; warm container $container_id"
deadline_ms="$(python3 -c 'import sys,time; print(int((time.time() + float(sys.argv[1])) * 1000))' "$PRE_S")"
processing_count=0
while (( $(now_ms) < deadline_ms )); do
  processing_count="$(
    docker exec t5-postgres psql -U t5app -d payments -tAc \
      "SELECT COUNT(*) FROM payments WHERE seller_id='$SELLER_ID' AND status='processing';"
  )"
  [[ "$processing_count" == "0" ]] || break
  sleep 0.1
done
if [[ "$processing_count" != "0" ]]; then
  event "Observed $processing_count in-flight processing payment(s)"
  sleep 0.5
else
  event "No in-flight payment observed within ${PRE_S}s; terminating the warm container anyway"
fi
payment_api_containers="$(docker ps --format '{{.ID}} {{.Names}}' | awk '$2 ~ /payment-api/')"
event "Payment API containers at termination: ${payment_api_containers//$'\n'/; }"
active_container_id="$(
  printf '%s\n' "$payment_api_containers" | awk 'NF { print $1; exit }'
)"
[[ -z "$active_container_id" ]] || container_id="$active_container_id"
KILL_MS="$(now_ms)"
event "Terminating payment-api container $container_id"
docker kill "$container_id" >/dev/null
sleep "$POST_S"
RECOVERY_END_MS="$(now_ms)"
cleanup
event "Load stopped; checking duplicate idempotency keys"

duplicate_count="$(
  docker exec t5-postgres psql -U t5app -d payments -tAc \
    "SELECT COUNT(*) FROM (SELECT idempotency_key FROM payments WHERE seller_id='$SELLER_ID' GROUP BY idempotency_key HAVING COUNT(*) > 1) duplicate_keys;"
)"
processing_count="$(
  docker exec t5-postgres psql -U t5app -d payments -tAc \
    "SELECT COUNT(*) FROM payments WHERE seller_id='$SELLER_ID' AND status='processing';"
)"

python3 - "$CSV" "$T0_MS" "$KILL_MS" "$RECOVERY_END_MS" "$duplicate_count" "$OUT/summary.txt" "$SELLER_ID" "$processing_count" <<'PY'
import csv
import sys

csv_path, started_ms, kill_ms, end_ms, duplicate_count, summary_path, seller_id, processing_count = sys.argv[1:]
started_ms, kill_ms, end_ms = map(int, (started_ms, kill_ms, end_ms))
rows = []
with open(csv_path, newline="", encoding="utf-8") as source:
    rows = list(csv.DictReader(source))

def healthy(code):
    return code in {"201", "402"}

def p95(values):
    values = sorted(values)
    return values[max(0, int(len(values) * 0.95) - 1)] if values else 0

before = [row for row in rows if started_ms <= int(row["epoch_ms"]) < kill_ms]
after = [row for row in rows if kill_ms <= int(row["epoch_ms"]) <= end_ms]
first_healthy = next((row for row in after if healthy(row["http_code"])), None)
failures = [row for row in rows if not healthy(row["http_code"])]
lines = [
    "Scenario A — measured in the local prototype",
    f"seller_id: {seller_id}",
    f"requests: {len(rows)}; failed final responses/timeouts: {len(failures)}",
    f"requests retried: {sum(int(row['attempts']) > 1 for row in rows)}",
    f"before failure: {len(before)} requests; p95 {p95([int(r['latency_ms']) for r in before])} ms",
    f"after container termination: {len(after)} requests; "
    f"failed {sum(not healthy(r['http_code']) for r in after)}; "
    f"p95 {p95([int(r['latency_ms']) for r in after])} ms",
    "first healthy response after termination: " + (
        f"{(int(first_healthy['epoch_ms']) - kill_ms) / 1000:.2f} s"
        if first_healthy else "none observed"
    ),
    f"duplicate idempotency keys in PostgreSQL: {duplicate_count.strip()}",
    f"payments left in processing: {processing_count.strip()}",
    "HTTP codes: " + ", ".join(
        f"{code}={sum(row['http_code'] == code for row in rows)}"
        for code in sorted({row["http_code"] for row in rows})
    ),
]
with open(summary_path, "w", encoding="utf-8") as output:
    output.write("\n".join(lines) + "\n")
print("\n".join(lines))
PY

[[ "$duplicate_count" == "0" ]] || {
  echo "Duplicate idempotency keys detected; see $OUT" >&2
  exit 1
}
[[ "$processing_count" == "0" ]] || {
  echo "Abandoned processing payments detected; see $OUT" >&2
  exit 1
}
echo "Evidence saved under $OUT"
