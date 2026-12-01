# Invocaciones internas síncronas — STATUS: DRAFT

`t5-payment-api` invoca estas dos funciones con `lambda.invoke(InvocationType="RequestResponse")`. Las dos son de P2, pero el contrato se fija aquí para que P4 pueda forzar cada caso desde el cliente (con tokens y montos "mágicos") sin conocer el código.

## `t5-fraud-scoring`

**Entrada**
```json
{ "payment_id": "pay_...", "seller_id": "sel_123", "amount_minor": 2500,
  "currency": "USD", "country": "CO", "token": "tok_visa_approved", "trace_id": "tr_..." }
```
**Salida**
```json
{ "decision": "allow", "score": 0.12, "fallback_used": false, "rules_hit": [] }
```

| Regla del prototipo | Resultado |
|---|---|
| `amount_minor >= 1_000_000` | `block` |
| `500_000 <= amount_minor < 1_000_000` o `token == "tok_review"` | `review` |
| En otro caso | `allow` |

Si la función de fraude falla o excede 300 ms, payment-api aplica **fallback**: `allow` si `amount_minor < 50_000`, `review` en otro caso, y marca `fallback_used = true`. Esto aplica la ADR de la Delivery 2 sobre degradación del fraude.

## `t5-bank-sim`

**Entrada**
```json
{ "payment_id": "pay_...", "token": "tok_visa_approved", "amount_minor": 2500, "currency": "USD", "trace_id": "tr_..." }
```
**Salida**
```json
{ "status": "approved", "bank_reference": "bnk_abc123", "decline_code": null }
```
`status` puede ser `approved`, `declined` o `error`.

| Token | Comportamiento |
|---|---|
| `tok_visa_approved` (y cualquier otro) | `approved` |
| `tok_card_declined` | `declined`, `decline_code = "insufficient_funds"` |
| `tok_bank_timeout` | Duerme más de `BANK_TIMEOUT_MS`, así que payment-api deja el pago en `pending` |
| `tok_bank_error` | `error`, así que payment-api deja el pago en `failed` con `bank_error` |

Además, `BANK_LATENCY_MS`, `BANK_ERROR_RATE` y `BANK_TIMEOUT_RATE` inyectan fallas aleatorias. Se usan en las pruebas de carga y de chaos.

## Mapeo a estado final (lo aplica payment-api)

| Fraude | Banco | Estado | HTTP |
|---|---|---|---|
| block | (no se llama) | failed / `fraud_blocked` | 402 |
| review | (no se llama) | requires_review | 201 |
| allow | approved | authorized | 201 |
| allow | declined | failed / `card_declined` | 402 |
| allow | error | failed / `bank_error` | 402 |
| allow | timeout | pending | 201 |

Cada estado final genera **una** fila en `outbox`, cuyo `event_type` es `payment.<estado>`.

## Recuperación de una reserva abandonada (payment-api)

La tabla de idempotencia mantiene un lease de 20 segundos, mayor que el timeout Lambda de 15
segundos. Mientras el lease está vigente, el POST repetido responde 409 con `Retry-After`.
Vencido el lease, payment-api reclama la reserva condicionalmente y consulta PostgreSQL antes
de invocar cualquier dependencia:

- Sin fila para la key: empieza el flujo con el `payment_id` original de la reserva.
- Pago `processing`: pasa a `pending` e inserta `payment.pending` en `outbox` dentro de una
  transacción. No repite la autorización bancaria ni la evaluación de fraude.
- Pago terminal: reconstruye la respuesta desde PostgreSQL y completa el registro de
  idempotencia; publica el evento si todavía está pendiente.

Si PostgreSQL no está disponible, responde 503 con `Retry-After` y conserva la misma
`Idempotency-Key` para el siguiente intento.
