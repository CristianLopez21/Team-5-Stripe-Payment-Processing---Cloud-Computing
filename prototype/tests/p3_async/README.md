# P3 asynchronous-path tests

These cover the outbox relay, the ledger worker, and the webhook worker.

## Unit tests (no Docker)

The unit tests use mocks and the standard library only:

```bash
python3 -m unittest discover -s prototype/tests/p3_async -v
```

They assert the P3 "definition of done":

- **Exactly-once effect.** The same `payment.authorized` event delivered three times
  produces exactly **one** ledger journal (`processed_events` deduplication).
- **Balanced double entry.** `payment.authorized` posts `D buyer_funds_receivable` and
  `C seller_payable:<seller_id>` for `amount_minor`; debits equal credits.
- **Non-authorized events** (`failed`, `pending`, `requires_review`) record an auditable
  journal with no entries (Day-0 decision, `delivery_4/plan/P3-camino-asincrono.md`).
- **Partial batch failure.** A poison message (schema-invalid body) is reported in
  `batchItemFailures` without blocking the healthy messages in the same batch, so it
  reaches the DLQ after `maxReceiveCount` while the rest succeed.
- **Database unavailable** is reported as a batch item failure (ledger) or raised
  (relay), so the message/backlog is retried rather than dropped.
- **HMAC signature** round-trips through `verify_signature()`, rejects a wrong secret,
  a tampered body, and a stale timestamp. Webhook backoff grows exponentially and is
  capped.
- **Outbox relay** claims unsent rows, publishes them in batches, and marks `sent_at`.

## Integration (local Floci + PostgreSQL)

Bring the stack up first (`prototype/setup.sh`). You can drive the async path without
the P2 API:

```bash
source prototype/.env.generated

# 1. Inject an event straight into the ledger queue:
curl -s -X POST "$AWS_ENDPOINT_URL/" \
  -H 'Content-Type: application/x-amz-json-1.0' -H 'X-Amz-Target: AmazonSQS.SendMessage' \
  -d "{\"QueueUrl\":\"$QUEUE_EVENTS_URL\",\"MessageBody\":$(python3 -c 'import json,sys;print(json.dumps(open("prototype/tests/p3_async/fixtures/authorized.json").read()))')}"

# 2. Watch the workers:
make -C prototype logs FN=ledger_worker
make -C prototype logs FN=webhook_worker

# 3. Confirm one journal, balanced, and a recorded webhook delivery:
psql postgresql://t5app:t5localpass@localhost:5432/payments \
  -c "SELECT j.journal_id, e.account, e.direction, e.amount_minor
        FROM ledger_journals j JOIN ledger_entries e USING (journal_id);"
docker logs t5-webhook-receiver | tail
```

Send the same fixture three times and confirm the journal count stays at one.

For the outbox relay, insert an `outbox` row by hand (with a `payments` row for the FK)
and run `make -C prototype invoke FN=outbox_relay PAYLOAD='{}'`; the row's `sent_at`
becomes non-null and a message appears on `t5-payment-events`.

## Scenario C (destructive)

`prototype/chaos/scenario_c.sh` stops `t5-postgres` for `DOWN_S` seconds (default 180)
under load, samples queue and DLQ depth every `TICK_S` seconds, restarts the database,
drains the backlog, and checks three invariants: the queues drain, there are no
duplicate ledger journals, and the journal count equals the authorized-payment count.
Evidence is written under `delivery_4/evidence/chaos-c/<run-id>/`. Run it only against
the disposable local environment.

If a genuinely poisoned message ever lands on a DLQ, move it back with
`python3 prototype/chaos/redrive_dlq.py payment_events` (or `notifications`).
