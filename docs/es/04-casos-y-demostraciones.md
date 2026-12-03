# 4. Casos y demostraciones

Cada caso tiene: **qué demuestra**, **cómo ejecutarlo** (dashboard o terminal), **qué responde** y
**cómo comprobarlo** detrás de la API. Todas las respuestas de este documento son reales, tomadas
del entorno local.

Antes de empezar, desde `prototype/`:

```bash
./setup.sh
set -a; source .env.generated; set +a      # deja API_BASE_URL en el entorno
```

Atajo para los ejemplos de terminal:

```bash
pagar() {   # pagar '<json>' [idempotency-key]
  curl -s -i -X POST "$API_BASE_URL/v1/payments" -H 'Content-Type: application/json' \
       ${2:+-H "Idempotency-Key: $2"} -d "$1"
}
BASE='{"seller_id":"sel_123","amount_minor":2500,"currency":"USD","payment_method":{"token":"tok_visa_approved"}}'
```

Los **tokens mágicos** de la tarjeta y los **montos** controlan el resultado:

| Entrada | Componente que decide | Resultado |
|---|---|---|
| `tok_visa_approved` | banco | 201 `authorized` |
| `tok_card_declined` | banco | 402 `card_declined` |
| `tok_bank_error` | banco | 402 `bank_error` |
| `tok_bank_timeout` | banco (no responde en 3 s) | 201 `pending` |
| `tok_review` o monto ≥ 500 000 | fraude | 201 `requires_review` |
| monto ≥ 1 000 000 | fraude | 402 `fraud_blocked` |

> **Tres formas de correr los casos.** (1) Dashboard → pestaña **Cases** → botón «Run all»
> (14 casos con verificación automática); (2) `python3 client/scenarios.py` (8 casos con
> aserciones); (3) uno por uno con `curl`, como se muestra abajo.

![Casos en el dashboard](../img/03-cases.png)

---

## Caso 1 · Pago aprobado

**Demuestra** el camino feliz completo: idempotencia, fraude, banco, transacción con outbox,
ledger y webhook.

```bash
K=$(uuidgen); pagar "$BASE" $K
```

```
HTTP/1.1 201 Created
{"payment_id":"pay_01M8X0YDA9P29XTZWYD5M17FE3","seller_id":"sel_123","amount_minor":2500,
 "currency":"USD","status":"authorized","failure_reason":null,
 "fraud":{"decision":"allow","score":0.12,"fallback_used":false},
 "trace_id":"tr_40c052c3441c4a97ad26651cfa266593", ...}
```

**Cómo comprobarlo:**

```bash
PID=pay_01M8X0YDA9P29XTZWYD5M17FE3          # usa el tuyo
docker exec t5-postgres psql -U t5app -d payments -c \
  "SELECT status, fraud_decision, bank_reference FROM payments WHERE payment_id='$PID'"
docker exec t5-postgres psql -U t5app -d payments -c \
  "SELECT event_type, sent_at IS NOT NULL AS publicado FROM outbox WHERE payment_id='$PID'"
docker exec t5-postgres psql -U t5app -d payments -c \
  "SELECT e.account, e.direction, e.amount_minor FROM ledger_entries e
     JOIN ledger_journals j USING (journal_id) WHERE j.payment_id='$PID'"
docker logs t5-webhook-receiver 2>&1 | grep $PID
```

Debes ver: el pago en `authorized`; un evento `payment.authorized` publicado; dos líneas del
ledger (`buyer_funds_receivable` **D** 2500 y `seller_payable:sel_123` **C** 2500); y la línea
del receptor con la cabecera `Stripe-Signature: t=…,v1=…`.

En el dashboard: pestaña **Payments & traces** → clic en el pago. La traza muestra los cinco pasos con sus
tiempos (en el ejemplo, el evento se publicó 22 ms después del commit y el asiento quedó 892 ms
después de crear el pago).

![Traza de un pago](../img/04-trace.png)

`make demo` (o `python3 client/demo.py`) hace exactamente este recorrido y lo imprime paso a paso:
POST → GET → fila del outbox → `ledger_journals` → logs del ledger-worker → entrega en DynamoDB.

## Caso 2 · Reintento con la misma key (replay)

**Demuestra** que un cliente que reintenta (porque se le cortó la red, por ejemplo) **no cobra dos
veces**: recibe la misma respuesta y el mismo `payment_id`.

```bash
pagar "$BASE" $K          # misma K del caso 1
```

```
HTTP/1.1 201 Created
Idempotent-Replayed: true
{"payment_id":"pay_01M8X0YDA9P29XTZWYD5M17FE3", ... mismo cuerpo ...}
```

**Comprobar:** `SELECT count(*) FROM payments WHERE idempotency_key LIKE 'sel_123#<K>'` devuelve 1.
En el dashboard, en la pestaña **Create payment**, el botón «Resend same (replay)» reenvía la última petición
con la misma key; el historial la marca con ↺.

![Crear pago con replay](../img/02-create-payment.png)

## Caso 3 · Misma key con otro cuerpo

**Demuestra** que una key no se puede reutilizar para otra operación (protege contra errores del
cliente).

```bash
pagar '{"seller_id":"sel_123","amount_minor":9999,"currency":"USD","payment_method":{"token":"tok_visa_approved"}}' $K
```

```
HTTP/1.1 409 Conflict
{"error":{"code":"idempotency_conflict","message":"Idempotency-Key was used with a different request",...}}
```

La API compara el SHA-256 del cuerpo normalizado con el `request_hash` guardado en DynamoDB.

## Caso 4 · Tarjeta rechazada

```bash
pagar '{"seller_id":"sel_123","amount_minor":2500,"currency":"USD","payment_method":{"token":"tok_card_declined"}}' $(uuidgen)
```

```
HTTP/1.1 402 Payment Required
{"payment_id":"pay_01M8X0YDGCT3W6HG6E209CS50S", ..., "status":"failed","failure_reason":"card_declined", ...}
```

El pago **sí queda registrado** (con estado `failed`) y emite `payment.failed`: el ledger escribe
un asiento auditable sin líneas y el vendedor recibe el webhook del fallo.

## Caso 5 · Error del banco

```bash
pagar '{"seller_id":"sel_123","amount_minor":2500,"currency":"USD","payment_method":{"token":"tok_bank_error"}}' $(uuidgen)
```

```
HTTP/1.1 402 Payment Required
{... "status":"failed","failure_reason":"bank_error" ...}
```

## Caso 6 · Timeout del banco

**Demuestra** el manejo de un banco lento: la API no espera indefinidamente. A los 3 s corta y
deja el pago en `pending` (la latencia de este caso es ~3 s, el timeout).

```bash
pagar '{"seller_id":"sel_123","amount_minor":2500,"currency":"USD","payment_method":{"token":"tok_bank_timeout"}}' $(uuidgen)
```

```
HTTP/1.1 201 Created
{... "status":"pending", "created_at":"…04:00:05.434Z","updated_at":"…04:00:08.459Z" ...}
```

## Caso 7 · Revisión de fraude (token o monto)

```bash
pagar '{"seller_id":"sel_123","amount_minor":2500,"currency":"USD","payment_method":{"token":"tok_review"}}' $(uuidgen)
pagar '{"seller_id":"sel_123","amount_minor":500000,"currency":"USD","payment_method":{"token":"tok_visa_approved"}}' $(uuidgen)
```

```
HTTP/1.1 201 Created
{... "status":"requires_review", "fraud":{"decision":"review","score":0.75,"fallback_used":false} ...}
```

Con `review` el banco **no se llama**: el pago espera revisión manual.

## Caso 8 · Bloqueo por fraude

```bash
pagar '{"seller_id":"sel_123","amount_minor":1000000,"currency":"USD","payment_method":{"token":"tok_visa_approved"}}' $(uuidgen)
```

```
HTTP/1.1 402 Payment Required
{... "status":"failed","failure_reason":"fraud_blocked","fraud":{"decision":"block","score":0.99,...} ...}
```

## Caso 9 · Petición inválida

```bash
pagar '{"seller_id":"sel_123","amount_minor":-5,"currency":"USD","payment_method":{"token":"tok_visa_approved"}}' $(uuidgen)
```

```
HTTP/1.1 400 Bad Request
{"error":{"code":"invalid_request","message":"amount_minor must be an integer between 1 and 99999999",...}}
```

Otras validaciones: moneda de 3 letras, `payment_method.token` obligatorio, campos desconocidos
rechazados. Nada de esto toca la base de datos.

## Caso 10 · Sin Idempotency-Key

```bash
pagar "$BASE"
```

```
HTTP/1.1 400 Bad Request
{"error":{"code":"invalid_request","message":"Idempotency-Key must contain between 8 and 64 characters",...}}
```

Toda escritura exige key: es lo que hace seguros los reintentos.

## Caso 11 · Consultar un pago

```bash
curl -s "$API_BASE_URL/v1/payments/$PID"          # 200 con el estado actual
curl -s "$API_BASE_URL/v1/payments/pay_no_existe" # 404
```

```
{"error":{"code":"not_found","message":"Payment not found","trace_id":"tr_e40134a09e934573bd2befab87b87db6"}}
```

---

## Demostraciones del camino asíncrono

### A · El outbox relay como red de seguridad

La API publica el evento justo después del commit. Si esa publicación falla, la fila del outbox
queda con `sent_at = NULL` y el **outbox relay** (cada minuto, por EventBridge) la publica. Para
verlo a mano:

```bash
# filas pendientes (normalmente 0)
docker exec t5-postgres psql -U t5app -d payments -c "SELECT count(*) FROM outbox WHERE sent_at IS NULL"
make invoke FN=outbox_relay          # o dashboard → Queues & webhooks → Invoke outbox relay
```

El escenario C lo demuestra a gran escala: los pagos confirmados justo antes de la caída de la BD
quedan esperando y salen al recuperarse.

### B · Deduplicación del ledger

SQS entrega **al menos una vez**, así que un evento puede llegar dos veces. El ledger-worker
inserta primero en `processed_events (consumer, event_id)` con `ON CONFLICT DO NOTHING`; si ya
existía, no escribe nada. Además `ledger_journals.event_id` es `UNIQUE`. Para verificar que nunca
hubo doble contabilización:

```bash
docker exec t5-postgres psql -U t5app -d payments -c "
  SELECT count(*) AS pagos_contabilizados_dos_veces FROM (
    SELECT j.payment_id FROM ledger_journals j
     WHERE EXISTS (SELECT 1 FROM ledger_entries e WHERE e.journal_id = j.journal_id)
     GROUP BY j.payment_id HAVING count(*) > 1) d"
```

En el dashboard este valor aparece en **Overview → Invariants**.

### C · El ledger siempre cuadra

Un trigger diferido (`trg_journal_balanced`) rechaza en el commit cualquier asiento cuyo total de
débitos no sea igual al de créditos.

```bash
docker exec t5-postgres psql -U t5app -d payments -c "
  SELECT sum(CASE WHEN direction='D' THEN amount_minor ELSE -amount_minor END) AS diferencia FROM ledger_entries"
```

Siempre debe dar 0. Pestaña **Ledger** del dashboard:

![Ledger](../img/05-ledger.png)

### D · Firma de los webhooks

Cada webhook lleva `Stripe-Signature: t=<epoch>,v1=<HMAC-SHA256(secret, "<t>.<body>")>`. El
vendedor recalcula el HMAC con su secreto y rechaza firmas viejas (más de 300 s). La función
`verify_signature` en `src/webhook_worker/handler.py` muestra la verificación del lado del vendedor.

```bash
docker logs t5-webhook-receiver 2>&1 | tail -1
# {"ts": "...", "path": "/hook", "signature": "t=1796269893,v1=b66e6c40...", "body": "{\"event_id\":...,
#  \"event_type\":\"payment.authorized\",...,\"ledger_journal_id\":\"jrn_ba3d...\"}", "responded": 200}
```

### E · Vendedor caído: reintentos y DLQ

`WEBHOOK_FAIL=1` hace que el receptor responda 500 a todo.

```bash
WEBHOOK_FAIL=1 docker compose up -d webhook-receiver     # el vendedor "se cae"
pagar "$BASE" $(uuidgen)
```

A los pocos segundos la entrega queda en `retrying` con 1 intento y HTTP 500, y el mensaje sigue
en vuelo en `t5-notifications` (dashboard → **Queues & webhooks**). Si el vendedor vuelve antes del
quinto intento, la siguiente recepción lo entrega:

```bash
WEBHOOK_FAIL=0 docker compose up -d webhook-receiver     # el vendedor vuelve
```

En la prueba local, el pago `pay_01M8X0Z3HTSHKT451BTFDHMXBP` quedó en `retrying` (1 intento,
HTTP 500) y pasó a `delivered` en el segundo intento (HTTP 200), una vez restaurado el receptor.

Si el vendedor sigue caído, tras 5 recepciones el mensaje pasa a `t5-notifications-dlq`. Para
reprocesarlo cuando el vendedor vuelva:

```bash
python3 chaos/redrive_dlq.py notifications     # o dashboard → Redrive DLQ notifications
```

La corrida completa está en `delivery_4/evidence/webhook-retry/20261202-221203/` (5 intentos y
DLQ a los 313 s). Floci reentrega según la visibilidad de la cola (60 s) y no aplica la visibilidad
por mensaje, así que el calendario 30-60-120-240 s se verifica con pruebas unitarias
(`tests/p3_async`). En AWS ese calendario da ~450 s de reintentos; el anterior (2-4-8-16 s) habría
mandado el webhook a la DLQ en ~30 s (ADR-D4-05).

### F · Política de respaldo del fraude

Si `fraud-scoring` no responde en 0.3 s, la API no se cae: aplica `allow` si el monto es menor a
50 000 y `review` si no, y marca `fraud_fallback = true`. Ocurre en la primera petición tras
desplegar (arranque en frío). Para verlo:

```bash
docker exec t5-postgres psql -U t5app -d payments -c \
  "SELECT payment_id, amount_minor, fraud_decision FROM payments WHERE fraud_fallback"
```

---

## Pruebas automatizadas

| Comando | Qué cubre | Resultado esperado |
|---|---|---|
| `make test-infra` | 42 recursos del contrato | todos `✓` |
| `python3 client/scenarios.py` | 8 casos contra la API real | 8 `PASS` |
| `python3 -m unittest discover -s tests/p2_sync -v` | idempotencia, lease, fraude, banco, validación | OK (algunas omitidas sin Floci) |
| `P2_INTEGRATION=1 python3 -m unittest discover -s tests/p2_sync -v` | integración contra Floci | OK |
| `python3 -m unittest discover -s tests/p3_async -v` | relay, ledger, dedup, firma, backoff | OK |
| `client/.venv/bin/python -m unittest discover -s tests/p4_client -t . -v` | cliente, mock y percentiles | OK |

Todas se pueden lanzar desde el dashboard (pestaña **Run**).

Siguiente: [Resiliencia y resultados](05-resiliencia-y-resultados.md).
