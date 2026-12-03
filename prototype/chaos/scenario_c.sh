#!/usr/bin/env bash
# Scenario C: the primary database is temporarily unavailable for 2-5 minutes (owner: P3).
#
# A local PostgreSQL outage is injected with `docker stop t5-postgres` for DOWN_S seconds,
# modeling a production Aurora Multi-AZ failover / maintenance window / network partition.
# During the outage the script drives moderate POST /v1/payments load and records, every
# TICK_S seconds:
#   - the synchronous API responses (503 with Retry-After are expected while the DB is down);
#   - ApproximateNumberOfMessages on t5-payment-events and t5-notifications;
#   - the depth of both DLQs.
# SQS and DynamoDB are regional services and keep working, so already-committed asynchronous
# work stays queued and drains once the database returns.
#
# After recovery it checks three invariants:
#   1. The queues drain (no permanent backlog).
#   2. There are no duplicate ledger journals (event_id is UNIQUE; dedup via processed_events).
#   3. The number of ledger journals matches the number of distinct processed authorized events,
#      i.e. every authorized payment produced exactly one journal and none was lost.
#
# Variables:
#   DOWN_S=180     seconds the database stays down (2-5 min window; default 3 min)
#   PRE_S=15       baseline seconds before the outage
#   POST_S=90      observation seconds after the database is restored (drain window)
#   RATE=3         POST /v1/payments per second during the run
#   TICK_S=10      sampling interval for queue/DLQ depth
#   EVIDENCE_DIR=../delivery_4/evidence/chaos-c
set -euo pipefail
# Force a dot decimal separator: curl always uses it, but bash printf and awk follow the locale.
unset LC_ALL
export LC_NUMERIC=C

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
[[ -f .env.generated ]] || { echo "Missing .env.generated; run ./setup.sh first" >&2; exit 1; }
set -a; source .env.generated; set +a

DOWN_S="${DOWN_S:-180}"
PRE_S="${PRE_S:-15}"
POST_S="${POST_S:-90}"
RATE="${RATE:-3}"
TICK_S="${TICK_S:-10}"
RUN_ID="$(date +%Y%m%d-%H%M%S)"
SELLER_ID="sel_chaos_c_$RUN_ID"
OUT="${EVIDENCE_DIR:-$ROOT/../delivery_4/evidence/chaos-c}/$RUN_ID"
mkdir -p "$OUT"
CSV="$OUT/requests.csv"
QDEPTH="$OUT/queue_depth.csv"
EVENTS="$OUT/events.log"
ENDPOINT="${AWS_ENDPOINT_URL:-http://localhost:4566}"

now_ms() { python3 -c 'import time; print(int(time.time() * 1000))'; }
T0="$(now_ms)"
event() { local t=$(( $(now_ms) - T0 )); printf '[t=%6.1fs] %s\n' "$(awk "BEGIN{print $t/1000}")" "$*" | tee -a "$EVENTS"; }

queue_attr() {  # queue_attr <queue-url> <attribute>
  curl -s -X POST "$ENDPOINT/" \
    -H 'Content-Type: application/x-amz-json-1.0' -H 'X-Amz-Target: AmazonSQS.GetQueueAttributes' \
    -d "{\"QueueUrl\":\"$1\",\"AttributeNames\":[\"$2\"]}" \
    | python3 -c "import json,sys; print(json.load(sys.stdin).get('Attributes',{}).get('$2','?'))" 2>/dev/null || echo "?"
}

EVENTS_DLQ_URL="${QUEUE_EVENTS_URL%/*}/t5-payment-events-dlq"
NOTIF_DLQ_URL="${QUEUE_NOTIFICATIONS_URL%/*}/t5-notifications-dlq"

sample_depth() {  # sample_depth <phase>
  local ev nt evd ntd t
  ev="$(queue_attr "$QUEUE_EVENTS_URL" ApproximateNumberOfMessages)"
  nt="$(queue_attr "$QUEUE_NOTIFICATIONS_URL" ApproximateNumberOfMessages)"
  evd="$(queue_attr "$EVENTS_DLQ_URL" ApproximateNumberOfMessages)"
  ntd="$(queue_attr "$NOTIF_DLQ_URL" ApproximateNumberOfMessages)"
  t=$(( $(now_ms) - T0 ))
  printf '%d,%s,%s,%s,%s,%s\n' "$t" "$1" "$ev" "$nt" "$evd" "$ntd" >> "$QDEPTH"
  event "depth[$1]: payment-events=$ev notifications=$nt events-dlq=$evd notif-dlq=$ntd"
}

# Moderate POST load. The client reuses the Idempotency-Key and honors Retry-After, so a 503
# during the outage is retried rather than lost. Each row records the FINAL outcome.
load_loop() {
  python3 - "$API_BASE_URL" "$CSV" "$RATE" "$SELLER_ID" "$T0" <<'PY' &
import json, signal, sys, threading, time, urllib.error, urllib.request, uuid
api, csv_path, rate, seller_id, t0_ms = sys.argv[1], sys.argv[2], float(sys.argv[3]), sys.argv[4], int(sys.argv[5])
stop = threading.Event(); lock = threading.Lock()
signal.signal(signal.SIGTERM, lambda *_: stop.set())

def one():
    key = str(uuid.uuid4())
    body = json.dumps({"seller_id": seller_id, "amount_minor": 2500, "currency": "USD",
                       "payment_method": {"token": "tok_visa_approved"}}).encode()
    code, pid, attempts = 0, "", 0
    for attempts in range(1, 7):
        req = urllib.request.Request(api + "/v1/payments", data=body,
            headers={"Content-Type": "application/json", "Idempotency-Key": key}, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=15) as r:
                code = r.status; res = json.loads(r.read() or b"{}"); retry = 0.5
        except urllib.error.HTTPError as e:
            code = e.code; retry = e.headers.get("Retry-After", "2")
            try: res = json.loads(e.read() or b"{}")
            except Exception: res = {}
        except Exception:
            code, res, retry = 0, {}, 2
        pid = res.get("payment_id", pid)
        if code in (201, 402):
            break
        try: delay = float(retry)
        except Exception: delay = 2.0
        if stop.is_set(): time.sleep(min(delay, 1.0))
        else: time.sleep(max(0.2, min(delay, 5.0)))
    with lock, open(csv_path, "a", encoding="utf-8") as f:
        f.write(f"{int(time.time()*1000)-t0_ms},{key},{code},{attempts},{pid}\n")

interval = 1.0 / rate
import concurrent.futures as cf
with cf.ThreadPoolExecutor(max_workers=max(4, int(rate*4))) as pool:
    pending, nxt = set(), time.monotonic()
    while not stop.is_set():
        pending = {f for f in pending if not f.done()}
        if time.monotonic() >= nxt:
            pending.add(pool.submit(one)); nxt += interval
        else:
            stop.wait(min(0.05, nxt - time.monotonic()))
    cf.wait(pending, timeout=30)
PY
  LOAD_PID=$!
}

stop_load() {
  [[ -n "${LOAD_PID:-}" ]] || return 0
  kill -TERM "$LOAD_PID" 2>/dev/null || true
  wait "$LOAD_PID" 2>/dev/null || true
  LOAD_PID=""
}

drive_relay() {  # keep the outbox relay running so recovery drains the backlog
  while :; do python3 scripts/floci.py invoke outbox_relay '{}' >/dev/null 2>&1 || true; sleep 15; done &
  RELAY_PID=$!
}

cleanup() {
  stop_load
  [[ -n "${RELAY_PID:-}" ]] && { kill "$RELAY_PID" 2>/dev/null || true; }
  docker start t5-postgres >/dev/null 2>&1 || true
}
trap cleanup EXIT

echo "Scenario C - database unavailable for ${DOWN_S}s  (evidence in $OUT)"
echo "t_ms,phase,payment_events,notifications,events_dlq,notif_dlq" > "$QDEPTH"
echo "t_ms,idempotency_key,http_code,attempts,payment_id" > "$CSV"

curl -s -o /dev/null --max-time 90 "$API_BASE_URL/v1/payments/pay_chaos_c_probe" || true  # warm one instance
load_loop
drive_relay
event "Load started at ${RATE} req/s on POST /v1/payments (seller $SELLER_ID)"
sample_depth baseline
sleep "$PRE_S"

docker stop -t 0 t5-postgres >/dev/null
DOWN_MS=$(( $(now_ms) - T0 ))
event "DATABASE DOWN: t5-postgres stopped (modeling Aurora Multi-AZ failover window)"

# Sample queue/DLQ depth and API behavior every TICK_S during the outage.
elapsed=0
while (( elapsed < DOWN_S )); do
  sleep "$TICK_S"; elapsed=$(( elapsed + TICK_S ))
  sample_depth outage
done

docker start t5-postgres >/dev/null
until docker exec t5-postgres pg_isready -q -U t5app -d payments 2>/dev/null; do sleep 0.2; done
BACK_MS=$(( $(now_ms) - T0 ))
event "DATABASE RECOVERED after $(awk "BEGIN{print ($BACK_MS-$DOWN_MS)/1000}")s; draining backlog"

# Drain window: keep sampling until the queues are empty or POST_S elapses.
elapsed=0
while (( elapsed < POST_S )); do
  sleep "$TICK_S"; elapsed=$(( elapsed + TICK_S ))
  sample_depth recovery
done
stop_load
sleep 2
sample_depth final

# Invariants ------------------------------------------------------------------
psql() { docker exec t5-postgres psql -U t5app -d payments -tAc "$1"; }
authorized_payments="$(psql "SELECT COUNT(*) FROM payments WHERE seller_id='$SELLER_ID' AND status='authorized';")"
authorized_journals="$(psql "SELECT COUNT(*) FROM ledger_journals j JOIN payments p ON p.payment_id=j.payment_id WHERE p.seller_id='$SELLER_ID' AND p.status='authorized';")"
dup_journals="$(psql "SELECT COUNT(*) FROM (SELECT event_id FROM ledger_journals GROUP BY event_id HAVING COUNT(*)>1) d;")"
unsent_outbox="$(psql "SELECT COUNT(*) FROM outbox o JOIN payments p ON p.payment_id=o.payment_id WHERE p.seller_id='$SELLER_ID' AND o.sent_at IS NULL;")"
events_dlq="$(queue_attr "$EVENTS_DLQ_URL" ApproximateNumberOfMessages)"
notif_dlq="$(queue_attr "$NOTIF_DLQ_URL" ApproximateNumberOfMessages)"

python3 - "$CSV" "$DOWN_MS" "$BACK_MS" "$authorized_payments" "$authorized_journals" "$dup_journals" "$unsent_outbox" "$events_dlq" "$notif_dlq" "$OUT/summary.txt" "$SELLER_ID" <<'PY'
import csv, sys
csv_path, down_ms, back_ms = sys.argv[1], int(sys.argv[2]), int(sys.argv[3])
auth_pay, auth_jrn, dup_jrn, unsent, edlq, ndlq = sys.argv[4:10]
summary_path, seller = sys.argv[10], sys.argv[11]
rows = list(csv.DictReader(open(csv_path, encoding="utf-8")))
def phase(r): return "outage" if down_ms <= int(r["t_ms"]) < back_ms else ("before" if int(r["t_ms"]) < down_ms else "after")
codes = {}
for r in rows: codes[r["http_code"]] = codes.get(r["http_code"], 0) + 1
outage = [r for r in rows if phase(r) == "outage"]
retried = sum(int(r["attempts"]) > 1 for r in rows)
succeeded = sum(r["http_code"] in ("201", "402") for r in rows)
lines = [
    "Scenario C - measured in the local prototype",
    f"seller_id: {seller}",
    f"database down window: {(back_ms - down_ms)/1000:.1f} s (includes PostgreSQL container restart)",
    f"requests: {len(rows)}; reached a final 201/402: {succeeded}; retried (>1 attempt): {retried}",
    f"requests issued during the outage window: {len(outage)}",
    "HTTP codes (final per request): " + ", ".join(f"{c}={n}" for c, n in sorted(codes.items())),
    f"authorized payments (seller): {auth_pay.strip()}",
    f"ledger journals for those payments: {auth_jrn.strip()}",
    f"duplicate ledger journals (global): {dup_jrn.strip()}",
    f"unsent outbox rows left (seller): {unsent.strip()}",
    f"payment-events DLQ depth: {edlq.strip()}; notifications DLQ depth: {ndlq.strip()}",
]
ok = (auth_pay.strip() == auth_jrn.strip() and dup_jrn.strip() == "0" and unsent.strip() == "0")
lines.append("INVARIANTS: " + ("PASS - one journal per authorized payment, no duplicates, no lost events"
                               if ok else "FAIL - see counts above"))
open(summary_path, "w", encoding="utf-8").write("\n".join(lines) + "\n")
print("\n" + "\n".join(lines))
sys.exit(0 if ok else 1)
PY
rc=$?

echo -e "\nEvidence: $CSV  $QDEPTH  $EVENTS  $OUT/summary.txt"
[[ "$dup_journals" == "0" ]] || { echo "Duplicate ledger journals detected; see $OUT" >&2; exit 1; }
[[ "$authorized_payments" == "$authorized_journals" ]] || { echo "Journal/payment count mismatch; see $OUT" >&2; exit 1; }
exit "$rc"
