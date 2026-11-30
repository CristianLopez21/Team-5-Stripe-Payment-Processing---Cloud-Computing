# Tablas DynamoDB — STATUS: DRAFT

Las dos son on-demand (`PAY_PER_REQUEST`), igual que DS-03 y DS-09 en la Delivery 3. Las crea P1 en `infrastructure/dynamodb.tf`.

## `idempotency` (DS-03), cuyo dueño es P2

| Atributo | Tipo | Descripción |
|---|---|---|
| `idempotency_key` (PK, HASH) | S | Valor del header `Idempotency-Key` con prefijo del vendedor: `sel_123#<key>` |
| `request_hash` | S | SHA-256 del body normalizado. Si la key coincide pero el hash es distinto, se responde 409. |
| `state` | S | `in_progress` o `completed` |
| `payment_id` | S | ID del pago creado |
| `response_status` | N | Código HTTP guardado |
| `response_body` | S | JSON guardado, que se devuelve en el replay |
| `expires_at` | N | Epoch en segundos, igual a creación + 86400. **TTL activado en este atributo.** |

Así se usa la tabla:
- La reserva se hace con `PutItem` y `ConditionExpression = attribute_not_exists(idempotency_key)`.
- Si la condición falla y `state = in_progress`, se responde 409 `idempotency_conflict` con el mensaje "request in progress".
- Si `state = completed`, se hace el replay.

## `webhook_deliveries` (DS-09), cuyo dueño es P3

| Atributo | Tipo | Descripción |
|---|---|---|
| `delivery_id` (PK, HASH) | S | `<event_id>#<endpoint>` |
| `event_id` | S | |
| `payment_id` | S | |
| `endpoint` | S | URL destino (en el prototipo, el receptor de webhooks de prueba) |
| `status` | S | `delivered` o `retrying` o `failed` |
| `attempts` | N | |
| `last_status_code` | N | |
| `signature` | S | Cabecera `Stripe-Signature`-like: `t=<ts>,v1=<hmac_sha256>` |
| `updated_at` | S | ISO-8601 |
| `expires_at` | N | TTL de 30 días |
