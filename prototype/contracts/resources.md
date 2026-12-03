# Resource names and environment variables — STATUS: FROZEN v1.0

This is the single source of truth for names. P1 creates these resources with **exactly** these names, and P2, P3, and P4 read them **only** from environment variables, never hard-coded.

## Conventions
- Region: `us-east-1`. Prefix: `t5-`. API Gateway stage: `dev`.
- Emulator endpoint: `http://localhost:4566` from the host. Inside Lambda, the `AWS_ENDPOINT_URL` variable is used, injected by P1.

## Lambdas

| Function | Folder | Handler | Owner | Trigger |
|---|---|---|---|---|
| `t5-payment-api` | `src/payment_api` | `handler.handler` | P2 | API Gateway (proxy) |
| `t5-fraud-scoring` | `src/fraud_scoring` | `handler.handler` | P2 | Synchronous invocation from payment-api |
| `t5-bank-sim` | `src/bank_sim` | `handler.handler` | P2 | Synchronous invocation from payment-api |
| `t5-outbox-relay` | `src/outbox_relay` | `handler.handler` | P3 | Scheduled every 1 min (EventBridge if Floci supports it; otherwise, the `make relay` loop) |
| `t5-ledger-worker` | `src/ledger_worker` | `handler.handler` | P3 | SQS `t5-payment-events` (batch 10, `ReportBatchItemFailures`) |
| `t5-webhook-worker` | `src/webhook_worker` | `handler.handler` | P3 | SQS `t5-notifications` (batch 10) |

All functions use the `python3.12` runtime, 256 MB, and a 10 s timeout. The exceptions are `t5-payment-api`, with 15 s, and `t5-bank-sim`, with 10 s.

## SQS queues

| Queue | DLQ | Visibility timeout | maxReceiveCount |
|---|---|---|---|
| `t5-payment-events` | `t5-payment-events-dlq` | 60 s | 5 |
| `t5-notifications` | `t5-notifications-dlq` | 60 s | 5 |

## Database
- RDS instance `t5-payments-db`, PostgreSQL 16, database `payments`, user `t5app`. The password is passed via environment variable; in the emulator it is `t5localpass`.
- The schema is in `contracts/schema.sql`.

## Environment variables (injected by Terraform)

| Variable | Used by | Example |
|---|---|---|
| `AWS_ENDPOINT_URL` | all | `http://floci:4566` (Docker network) |
| `AWS_REGION` | all | `us-east-1` |
| `DB_HOST` / `DB_PORT` / `DB_NAME` / `DB_USER` / `DB_PASSWORD` | payment-api, outbox-relay, ledger-worker | `postgres` / `5432` / `payments` / `t5app` / `t5localpass` |
| `TABLE_IDEMPOTENCY` | payment-api | `t5-idempotency` |
| `TABLE_WEBHOOK_DELIVERIES` | webhook-worker | `t5-webhook-deliveries` |
| `QUEUE_EVENTS_URL` | payment-api, outbox-relay | URL of `t5-payment-events` |
| `QUEUE_NOTIFICATIONS_URL` | ledger-worker | URL of `t5-notifications` |
| `FRAUD_FN` / `BANK_FN` | payment-api | `t5-fraud-scoring` / `t5-bank-sim` |
| `BANK_TIMEOUT_MS` | payment-api | `3000` |
| `BANK_LATENCY_MS` / `BANK_ERROR_RATE` / `BANK_TIMEOUT_RATE` | bank-sim | `50` / `0.0` / `0.0` |
| `WEBHOOK_SECRET` / `WEBHOOK_ENDPOINT` | webhook-worker | `whsec_local` / `http://webhook-receiver:8080/hook` |
| `OUTBOX_MIN_AGE_S` | outbox-relay | `10` |
| `LOG_LEVEL` | all | `INFO` |

## DynamoDB tables
- `t5-idempotency` and `t5-webhook-deliveries`. Details are in `dynamodb-tables.md`.

## Outputs printed by `setup.sh` (and used by P4)
- `API_BASE_URL`, `QUEUE_EVENTS_URL`, `QUEUE_NOTIFICATIONS_URL`. They are written to `prototype/.env.generated`.

## Logs (all functions)
One JSON line per event, with at least these fields: `ts`, `level`, `fn`, `trace_id`, `payment_id`, `event_id`, `msg`.
