# DynamoDB tables — STATUS: FROZEN v1.0

Both are on-demand (`PAY_PER_REQUEST`), like DS-03 and DS-09 in Delivery 3. P1 creates them in `infrastructure/dynamodb.tf`.

## `idempotency` (DS-03), owned by P2

| Attribute | Type | Description |
|---|---|---|
| `idempotency_key` (PK, HASH) | S | Value of the `Idempotency-Key` header, prefixed with the seller: `sel_123#<key>` |
| `request_hash` | S | SHA-256 of the normalized body. If the key matches but the hash differs, the API responds 409. |
| `state` | S | `in_progress` or `completed` |
| `payment_id` | S | Stable ID assigned when the key is reserved; reused when recovering a reservation that has no payment in PostgreSQL |
| `lease_expires_at` | N | Epoch seconds. An active reservation lasts 20 s; the lease is removed on completion. |
| `response_status` | N | Stored HTTP status code |
| `response_body` | S | Stored JSON, returned on replay |
| `expires_at` | N | Epoch seconds, equal to creation + 86400. **TTL enabled on this attribute.** |

How the table is used:
- The reservation is made with `PutItem` and `ConditionExpression = attribute_not_exists(idempotency_key)`.
- If the condition fails and `state = in_progress` with an active lease, the API responds 409 `idempotency_conflict` with message `request in progress` and a `Retry-After` header.
- If the lease has expired, a conditional `UpdateItem` claims the reservation. Before continuing, it reconciles with PostgreSQL: if there is no row, `payment_id` is reused; a `processing` row is changed to `pending` and gets an outbox event in the same transaction, without invoking the bank again; a terminal row rebuilds the response and completes the replay.
- If PostgreSQL is unavailable during reconciliation, the API responds 503 and the client must retry with the same key.
- If `state = completed`, the response is replayed.

## `webhook_deliveries` (DS-09), owned by P3

| Attribute | Type | Description |
|---|---|---|
| `delivery_id` (PK, HASH) | S | `<event_id>#<endpoint>` |
| `event_id` | S | |
| `payment_id` | S | |
| `endpoint` | S | Target URL (in the prototype, the test webhook receiver) |
| `status` | S | `delivered`, `retrying`, or `failed` |
| `attempts` | N | |
| `last_status_code` | N | |
| `signature` | S | `Stripe-Signature`-like header: `t=<ts>,v1=<hmac_sha256>` |
| `updated_at` | S | ISO-8601 |
| `expires_at` | N | 30-day TTL |
