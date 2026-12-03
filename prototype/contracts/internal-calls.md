# Synchronous internal invocations — STATUS: FROZEN v1.0

`t5-payment-api` invokes these two functions with `lambda.invoke(InvocationType="RequestResponse")`. Both belong to P2, but the contract is fixed here so that P4 can force each case from the client (with "magic" tokens and amounts) without knowing the code.

## `t5-fraud-scoring`

**Input**
```json
{ "payment_id": "pay_...", "seller_id": "sel_123", "amount_minor": 2500,
  "currency": "USD", "country": "CO", "token": "tok_visa_approved", "trace_id": "tr_..." }
```
**Output**
```json
{ "decision": "allow", "score": 0.12, "fallback_used": false, "rules_hit": [] }
```

| Prototype rule | Result |
|---|---|
| `amount_minor >= 1_000_000` | `block` |
| `500_000 <= amount_minor < 1_000_000` or `token == "tok_review"` | `review` |
| Otherwise | `allow` |

If the fraud function fails or exceeds 300 ms, payment-api applies a **fallback**: `allow` if `amount_minor < 50_000`, `review` otherwise, and sets `fallback_used = true`. This implements the Delivery 2 ADR on fraud degradation.

## `t5-bank-sim`

**Input**
```json
{ "payment_id": "pay_...", "token": "tok_visa_approved", "amount_minor": 2500, "currency": "USD", "trace_id": "tr_..." }
```
**Output**
```json
{ "status": "approved", "bank_reference": "bnk_abc123", "decline_code": null }
```
`status` can be `approved`, `declined`, or `error`.

| Token | Behavior |
|---|---|
| `tok_visa_approved` (and any other) | `approved` |
| `tok_card_declined` | `declined`, `decline_code = "insufficient_funds"` |
| `tok_bank_timeout` | Sleeps longer than `BANK_TIMEOUT_MS`, so payment-api leaves the payment as `pending` |
| `tok_bank_error` | `error`, so payment-api leaves the payment as `failed` with `bank_error` |

In addition, `BANK_LATENCY_MS`, `BANK_ERROR_RATE`, and `BANK_TIMEOUT_RATE` inject random failures. They are used in the load and chaos tests.

## Mapping to final state (applied by payment-api)

| Fraud | Bank | State | HTTP |
|---|---|---|---|
| block | (not called) | failed / `fraud_blocked` | 402 |
| review | (not called) | requires_review | 201 |
| allow | approved | authorized | 201 |
| allow | declined | failed / `card_declined` | 402 |
| allow | error | failed / `bank_error` | 402 |
| allow | timeout | pending | 201 |

Each final state produces **one** row in `outbox`, whose `event_type` is `payment.<state>`.

## Recovering an abandoned reservation (payment-api)

The idempotency table keeps a 20-second lease, longer than the 15-second Lambda timeout.
While the lease is active, a repeated POST responds 409 with `Retry-After`.
Once the lease expires, payment-api conditionally claims the reservation and queries PostgreSQL
before invoking any dependency:

- No row for the key: the flow starts with the reservation's original `payment_id`.
- `processing` payment: moves to `pending` and inserts `payment.pending` into `outbox` within a
  single transaction. It does not repeat the bank authorization or the fraud evaluation.
- Terminal payment: rebuilds the response from PostgreSQL and completes the idempotency
  record; publishes the event if it is still pending.

If PostgreSQL is unavailable, it responds 503 with `Retry-After` and keeps the same
`Idempotency-Key` for the next attempt.
