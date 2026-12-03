# 4. Cases and demos

Each case has: **what it demonstrates**, **how to run it** (dashboard or terminal), **what it
returns** and **how to check it** behind the API. All the responses in this document are real,
taken from the local environment.

Before starting, from `prototype/`:

```bash
./setup.sh
set -a; source .env.generated; set +a      # puts API_BASE_URL in the environment
```

Shortcut for the terminal examples:

```bash
pay() {   # pay '<json>' [idempotency-key]
  curl -s -i -X POST "$API_BASE_URL/v1/payments" -H 'Content-Type: application/json' \
       ${2:+-H "Idempotency-Key: $2"} -d "$1"
}
BASE='{"seller_id":"sel_123","amount_minor":2500,"currency":"USD","payment_method":{"token":"tok_visa_approved"}}'
```

The card's **magic tokens** and the **amounts** control the outcome:

| Input | Deciding component | Outcome |
|---|---|---|
| `tok_visa_approved` | bank | 201 `authorized` |
| `tok_card_declined` | bank | 402 `card_declined` |
| `tok_bank_error` | bank | 402 `bank_error` |
| `tok_bank_timeout` | bank (no answer within 3 s) | 201 `pending` |
| `tok_review` or amount ≥ 500 000 | fraud | 201 `requires_review` |
| amount ≥ 1 000 000 | fraud | 402 `fraud_blocked` |

> **Three ways to run the cases.** (1) Dashboard → **Cases** tab → "Run all" button
> (14 cases with automatic verification); (2) `python3 client/scenarios.py` (8 cases with
> assertions); (3) one by one with `curl`, as shown below.

![Cases in the dashboard](../img/03-cases.png)

---

## Case 1 · Approved payment

**Demonstrates** the complete happy path: idempotency, fraud, bank, transaction with outbox,
ledger and webhook.

```bash
K=$(uuidgen); pay "$BASE" $K
```

```
HTTP/1.1 201 Created
{"payment_id":"pay_01M8X0YDA9P29XTZWYD5M17FE3","seller_id":"sel_123","amount_minor":2500,
 "currency":"USD","status":"authorized","failure_reason":null,
 "fraud":{"decision":"allow","score":0.12,"fallback_used":false},
 "trace_id":"tr_40c052c3441c4a97ad26651cfa266593", ...}
```

**How to check it:**

```bash
PID=pay_01M8X0YDA9P29XTZWYD5M17FE3          # use your own
docker exec t5-postgres psql -U t5app -d payments -c \
  "SELECT status, fraud_decision, bank_reference FROM payments WHERE payment_id='$PID'"
docker exec t5-postgres psql -U t5app -d payments -c \
  "SELECT event_type, sent_at IS NOT NULL AS published FROM outbox WHERE payment_id='$PID'"
docker exec t5-postgres psql -U t5app -d payments -c \
  "SELECT e.account, e.direction, e.amount_minor FROM ledger_entries e
     JOIN ledger_journals j USING (journal_id) WHERE j.payment_id='$PID'"
docker logs t5-webhook-receiver 2>&1 | grep $PID
```

You should see: the payment in `authorized`; one published `payment.authorized` event; two ledger
lines (`buyer_funds_receivable` **D** 2500 and `seller_payable:sel_123` **C** 2500); and the
receiver line with the `Stripe-Signature: t=…,v1=…` header.

In the dashboard: **Payments & traces** tab → click the payment. The trace shows the five steps with
their timings (in the example, the event was published 22 ms after the commit and the journal was
written 892 ms after the payment was created).

![Trace of a payment](../img/04-trace.png)

`make demo` (or `python3 client/demo.py`) follows exactly this path and prints it step by step:
POST → GET → outbox row → `ledger_journals` → ledger-worker logs → delivery in DynamoDB.

## Case 2 · Retry with the same key (replay)

**Demonstrates** that a client that retries (because its network dropped, for example) **is not
charged twice**: it gets the same response and the same `payment_id`.

```bash
pay "$BASE" $K          # same K as in case 1
```

```
HTTP/1.1 201 Created
Idempotent-Replayed: true
{"payment_id":"pay_01M8X0YDA9P29XTZWYD5M17FE3", ... same body ...}
```

**Check:** `SELECT count(*) FROM payments WHERE idempotency_key LIKE 'sel_123#<K>'` returns 1.
In the dashboard, on the **Create payment** tab, the "Resend same (replay)" button resends the last
request with the same key; the history marks it with ↺.

![Create payment with replay](../img/02-create-payment.png)

## Case 3 · Same key with a different body

**Demonstrates** that a key cannot be reused for a different operation (it protects against client
mistakes).

```bash
pay '{"seller_id":"sel_123","amount_minor":9999,"currency":"USD","payment_method":{"token":"tok_visa_approved"}}' $K
```

```
HTTP/1.1 409 Conflict
{"error":{"code":"idempotency_conflict","message":"Idempotency-Key was used with a different request",...}}
```

The API compares the SHA-256 of the normalized body with the `request_hash` stored in DynamoDB.

## Case 4 · Declined card

```bash
pay '{"seller_id":"sel_123","amount_minor":2500,"currency":"USD","payment_method":{"token":"tok_card_declined"}}' $(uuidgen)
```

```
HTTP/1.1 402 Payment Required
{"payment_id":"pay_01M8X0YDGCT3W6HG6E209CS50S", ..., "status":"failed","failure_reason":"card_declined", ...}
```

The payment **is still recorded** (with status `failed`) and emits `payment.failed`: the ledger
writes an auditable journal with no lines and the seller receives the failure webhook.

## Case 5 · Bank error

```bash
pay '{"seller_id":"sel_123","amount_minor":2500,"currency":"USD","payment_method":{"token":"tok_bank_error"}}' $(uuidgen)
```

```
HTTP/1.1 402 Payment Required
{... "status":"failed","failure_reason":"bank_error" ...}
```

## Case 6 · Bank timeout

**Demonstrates** how a slow bank is handled: the API does not wait forever. After 3 s it cuts off
and leaves the payment in `pending` (the latency of this case is ~3 s, the timeout).

```bash
pay '{"seller_id":"sel_123","amount_minor":2500,"currency":"USD","payment_method":{"token":"tok_bank_timeout"}}' $(uuidgen)
```

```
HTTP/1.1 201 Created
{... "status":"pending", "created_at":"…04:00:05.434Z","updated_at":"…04:00:08.459Z" ...}
```

## Case 7 · Fraud review (token or amount)

```bash
pay '{"seller_id":"sel_123","amount_minor":2500,"currency":"USD","payment_method":{"token":"tok_review"}}' $(uuidgen)
pay '{"seller_id":"sel_123","amount_minor":500000,"currency":"USD","payment_method":{"token":"tok_visa_approved"}}' $(uuidgen)
```

```
HTTP/1.1 201 Created
{... "status":"requires_review", "fraud":{"decision":"review","score":0.75,"fallback_used":false} ...}
```

With `review` the bank **is not called**: the payment waits for manual review.

## Case 8 · Fraud block

```bash
pay '{"seller_id":"sel_123","amount_minor":1000000,"currency":"USD","payment_method":{"token":"tok_visa_approved"}}' $(uuidgen)
```

```
HTTP/1.1 402 Payment Required
{... "status":"failed","failure_reason":"fraud_blocked","fraud":{"decision":"block","score":0.99,...} ...}
```

## Case 9 · Invalid request

```bash
pay '{"seller_id":"sel_123","amount_minor":-5,"currency":"USD","payment_method":{"token":"tok_visa_approved"}}' $(uuidgen)
```

```
HTTP/1.1 400 Bad Request
{"error":{"code":"invalid_request","message":"amount_minor must be an integer between 1 and 99999999",...}}
```

Other validations: 3-letter currency, mandatory `payment_method.token`, unknown fields rejected.
None of this touches the database.

## Case 10 · No Idempotency-Key

```bash
pay "$BASE"
```

```
HTTP/1.1 400 Bad Request
{"error":{"code":"invalid_request","message":"Idempotency-Key must contain between 8 and 64 characters",...}}
```

Every write requires a key: that is what makes retries safe.

## Case 11 · Retrieving a payment

```bash
curl -s "$API_BASE_URL/v1/payments/$PID"               # 200 with the current status
curl -s "$API_BASE_URL/v1/payments/pay_does_not_exist" # 404
```

```
{"error":{"code":"not_found","message":"Payment not found","trace_id":"tr_e40134a09e934573bd2befab87b87db6"}}
```

---

## Asynchronous path demos

### A · The outbox relay as a safety net

The API publishes the event right after the commit. If that publish fails, the outbox row stays
with `sent_at = NULL` and the **outbox relay** (every minute, through EventBridge) publishes it. To
see it by hand:

```bash
# pending rows (normally 0)
docker exec t5-postgres psql -U t5app -d payments -c "SELECT count(*) FROM outbox WHERE sent_at IS NULL"
make invoke FN=outbox_relay          # or dashboard → Queues & webhooks → Invoke outbox relay
```

Scenario C demonstrates it at scale: payments committed right before the database outage wait and
go out once it recovers.

### B · Ledger deduplication

SQS delivers **at least once**, so an event can arrive twice. The ledger-worker first inserts into
`processed_events (consumer, event_id)` with `ON CONFLICT DO NOTHING`; if the row already existed,
it writes nothing. In addition, `ledger_journals.event_id` is `UNIQUE`. To verify that there was
never any double booking:

```bash
docker exec t5-postgres psql -U t5app -d payments -c "
  SELECT count(*) AS payments_booked_twice FROM (
    SELECT j.payment_id FROM ledger_journals j
     WHERE EXISTS (SELECT 1 FROM ledger_entries e WHERE e.journal_id = j.journal_id)
     GROUP BY j.payment_id HAVING count(*) > 1) d"
```

In the dashboard this value appears in **Overview → Invariants**.

### C · The ledger always balances

A deferred trigger (`trg_journal_balanced`) rejects at commit time any journal whose total debits
do not equal its total credits.

```bash
docker exec t5-postgres psql -U t5app -d payments -c "
  SELECT sum(CASE WHEN direction='D' THEN amount_minor ELSE -amount_minor END) AS difference FROM ledger_entries"
```

It must always be 0. **Ledger** tab of the dashboard:

![Ledger](../img/05-ledger.png)

### D · Webhook signature

Every webhook carries `Stripe-Signature: t=<epoch>,v1=<HMAC-SHA256(secret, "<t>.<body>")>`. The
seller recomputes the HMAC with its secret and rejects old signatures (more than 300 s). The
`verify_signature` function in `src/webhook_worker/handler.py` shows the seller-side verification.

```bash
docker logs t5-webhook-receiver 2>&1 | tail -1
# {"ts": "...", "path": "/hook", "signature": "t=1796269893,v1=b66e6c40...", "body": "{\"event_id\":...,
#  \"event_type\":\"payment.authorized\",...,\"ledger_journal_id\":\"jrn_ba3d...\"}", "responded": 200}
```

### E · Seller down: retries and DLQ

`WEBHOOK_FAIL=1` makes the receiver answer 500 to everything.

```bash
WEBHOOK_FAIL=1 docker compose up -d webhook-receiver     # the seller "goes down"
pay "$BASE" $(uuidgen)
```

A few seconds later the delivery is in `retrying` with 1 attempt and HTTP 500, and the message is
still in flight in `t5-notifications` (dashboard → **Queues & webhooks**). If the seller comes back
before the fifth attempt, the next receive delivers it:

```bash
WEBHOOK_FAIL=0 docker compose up -d webhook-receiver     # the seller comes back
```

In the local test, payment `pay_01M8X0Z3HTSHKT451BTFDHMXBP` was left in `retrying` (1 attempt,
HTTP 500) and moved to `delivered` on the second attempt (HTTP 200), once the receiver was restored.

If the seller stays down, after 5 receives the message moves to `t5-notifications-dlq`. To
reprocess it when the seller comes back:

```bash
python3 chaos/redrive_dlq.py notifications     # or dashboard → Redrive DLQ notifications
```

The full run is in `delivery_4/evidence/webhook-retry/20261202-221203/` (5 attempts and
DLQ after 313 s). Floci redelivers according to the queue visibility (60 s) and does not apply
per-message visibility, so the 30-60-120-240 s schedule is verified with unit tests
(`tests/p3_async`). On AWS that schedule gives ~450 s of retries; the previous one (2-4-8-16 s)
would have sent the webhook to the DLQ in ~30 s (ADR-D4-05).

### F · Fraud fallback policy

If `fraud-scoring` does not answer within 0.3 s, the API does not fail: it applies `allow` if the
amount is below 50 000 and `review` otherwise, and sets `fraud_fallback = true`. It happens on the
first request after a deployment (cold start). To see it:

```bash
docker exec t5-postgres psql -U t5app -d payments -c \
  "SELECT payment_id, amount_minor, fraud_decision FROM payments WHERE fraud_fallback"
```

---

## Automated tests

| Command | What it covers | Expected result |
|---|---|---|
| `make test-infra` | 42 contract resources | all `✓` |
| `python3 client/scenarios.py` | 8 cases against the real API | 8 `PASS` |
| `python3 -m unittest discover -s tests/p2_sync -v` | idempotency, lease, fraud, bank, validation | OK (some skipped without Floci) |
| `P2_INTEGRATION=1 python3 -m unittest discover -s tests/p2_sync -v` | integration against Floci | OK |
| `python3 -m unittest discover -s tests/p3_async -v` | relay, ledger, dedup, signature, backoff | OK |
| `client/.venv/bin/python -m unittest discover -s tests/p4_client -t . -v` | client, mock and percentiles | OK |

All of them can be launched from the dashboard (**Run** tab).

Next: [Resilience and results](05-resilience-and-results.md).
