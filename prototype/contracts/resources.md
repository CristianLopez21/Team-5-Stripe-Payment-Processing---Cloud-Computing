# Nombres de recursos y variables de entorno — STATUS: DRAFT

Esta es la fuente única de nombres. P1 crea estos recursos **exactamente** con estos nombres, y P2, P3 y P4 los leen **solo** desde variables de entorno, nunca escritos a mano en el código.

## Convenciones
- Región: `us-east-1`. Prefijo: `t5-`. Stage de API Gateway: `dev`.
- Endpoint del emulador: `http://localhost:4566` desde el host. Dentro de Lambda se usa la variable `AWS_ENDPOINT_URL`, que inyecta P1.

## Lambdas

| Función | Carpeta | Handler | Dueño | Trigger |
|---|---|---|---|---|
| `t5-payment-api` | `src/payment_api` | `handler.handler` | P2 | API Gateway (proxy) |
| `t5-fraud-scoring` | `src/fraud_scoring` | `handler.handler` | P2 | Invocación síncrona desde payment-api |
| `t5-bank-sim` | `src/bank_sim` | `handler.handler` | P2 | Invocación síncrona desde payment-api |
| `t5-outbox-relay` | `src/outbox_relay` | `handler.handler` | P3 | Programado cada 1 min (EventBridge si Floci lo soporta; si no, el bucle `make relay`) |
| `t5-ledger-worker` | `src/ledger_worker` | `handler.handler` | P3 | SQS `t5-payment-events` (batch 10, `ReportBatchItemFailures`) |
| `t5-webhook-worker` | `src/webhook_worker` | `handler.handler` | P3 | SQS `t5-notifications` (batch 10) |

Todas las funciones usan runtime `python3.12`, 256 MB y timeout de 10 s. Las excepciones son `t5-payment-api`, con 15 s, y `t5-bank-sim`, con 10 s.

## Colas SQS

| Cola | DLQ | Visibility timeout | maxReceiveCount |
|---|---|---|---|
| `t5-payment-events` | `t5-payment-events-dlq` | 60 s | 5 |
| `t5-notifications` | `t5-notifications-dlq` | 60 s | 5 |

## Base de datos
- Instancia RDS `t5-payments-db`, PostgreSQL 16, base `payments`, usuario `t5app`. La contraseña va por variable de entorno; en el emulador es `t5localpass`.
- El esquema está en `contracts/schema.sql`.

## Variables de entorno (las inyecta Terraform)

| Variable | Usada por | Ejemplo |
|---|---|---|
| `AWS_ENDPOINT_URL` | todas | `http://floci:4566` (red Docker) |
| `AWS_REGION` | todas | `us-east-1` |
| `DB_HOST` / `DB_PORT` / `DB_NAME` / `DB_USER` / `DB_PASSWORD` | payment-api, outbox-relay, ledger-worker | `postgres` / `5432` / `payments` / `t5app` / `t5localpass` |
| `TABLE_IDEMPOTENCY` | payment-api | `t5-idempotency` |
| `TABLE_WEBHOOK_DELIVERIES` | webhook-worker | `t5-webhook-deliveries` |
| `QUEUE_EVENTS_URL` | payment-api, outbox-relay | URL de `t5-payment-events` |
| `QUEUE_NOTIFICATIONS_URL` | ledger-worker | URL de `t5-notifications` |
| `FRAUD_FN` / `BANK_FN` | payment-api | `t5-fraud-scoring` / `t5-bank-sim` |
| `BANK_TIMEOUT_MS` | payment-api | `3000` |
| `BANK_LATENCY_MS` / `BANK_ERROR_RATE` / `BANK_TIMEOUT_RATE` | bank-sim | `50` / `0.0` / `0.0` |
| `WEBHOOK_SECRET` / `WEBHOOK_ENDPOINT` | webhook-worker | `whsec_local` / `http://webhook-receiver:8080/hook` |
| `OUTBOX_MIN_AGE_S` | outbox-relay | `10` |
| `LOG_LEVEL` | todas | `INFO` |

## Tablas DynamoDB
- `t5-idempotency` y `t5-webhook-deliveries`. El detalle está en `dynamodb-tables.md`.

## Salidas que imprime `setup.sh` (y que usa P4)
- `API_BASE_URL`, `QUEUE_EVENTS_URL`, `QUEUE_NOTIFICATIONS_URL`. Se escriben en `prototype/.env.generated`.

## Logs (todos)
Una línea JSON por evento, con al menos estos campos: `ts`, `level`, `fn`, `trace_id`, `payment_id`, `event_id`, `msg`.
