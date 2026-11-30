# P2: Camino síncrono (API de pagos, fraude y banco simulado)

**Objetivo.** Implementar todo lo que pasa desde que llega `POST /v1/payments` hasta que el pago queda en un estado y su evento está en la tabla `outbox` y en la cola. Es el corazón de UC-01.

## Archivos que posees (solo tú los editas)
- `prototype/src/payment_api/**`, `src/fraud_scoring/**`, `src/bank_sim/**`
- `prototype/src/common/**`: conexión a la BD con `pg8000`, logger JSON con `trace_id` y helper de cliente boto3 con `AWS_ENDPOINT_URL`. P3 lo **importa**; si P3 necesita algo nuevo, te lo pide o lo crea en su propia carpeta.
- `prototype/chaos/scenario_a.sh`
- `prototype/tests/p2_sync/**`
- `delivery_4/report/sections/04a-scenario-a.tex` y `05-revised-software-architecture.tex`

## Contratos
- **Implementas:** `openapi.yaml` e `internal-calls.md` (las dos funciones son tuyas).
- **Produces:** filas en `payments` y `outbox` (`schema.sql`), mensajes en `t5-payment-events` (`events.schema.json`) e ítems en `t5-idempotency` (`dynamodb-tables.md`).
- **Consumes:** las variables de entorno de `resources.md`.

## Entregables (checklist)

### `src/common/` (D1, para que P3 lo pueda importar pronto)
- [ ] `db.py`: `get_conn()` reutiliza la conexión entre invocaciones (variable global) y la reabre si está rota. Usa un timeout de conexión corto (2 s), que es clave para el Escenario C.
- [ ] `log.py`: `log(level, msg, **fields)`, que emite una línea JSON con `ts`, `fn`, `trace_id`, `payment_id` y `event_id`.
- [ ] `aws.py`: `client(name)` construye el cliente boto3 con `endpoint_url=os.environ.get("AWS_ENDPOINT_URL")`.

### `fraud_scoring` (D1)
- [ ] Reglas de `internal-calls.md` (block, review y allow por monto o token), con `score` determinista.

### `bank_sim` (D1)
- [ ] Respuestas por token mágico: `approved`, `declined`, `error` y timeout.
- [ ] Inyección aleatoria con `BANK_LATENCY_MS`, `BANK_ERROR_RATE` y `BANK_TIMEOUT_RATE`.

### `payment_api` (D1–D4)
- [ ] Router de evento proxy de API Gateway para `POST /v1/payments` y `GET /v1/payments/{id}`.
- [ ] Validación del body según `CreatePaymentRequest`. Si falla, responde 400 `invalid_request`.
- [ ] **Idempotencia** (DS-03):
  - [ ] `PutItem` condicional con `state=in_progress` y `request_hash`.
  - [ ] Si la key existe con otro hash, responde 409.
  - [ ] Si existe con `in_progress`, responde 409 con el mensaje "in progress".
  - [ ] Si existe con `completed`, hace el replay (status y body guardados, más `Idempotent-Replayed: true`).
  - [ ] Al terminar, `UpdateItem` a `completed` con la respuesta.
- [ ] Inserta `payments` en estado `processing`. Usa un ID `pay_` con ULID o similar.
- [ ] Invoca fraude con timeout de 300 ms y **fallback** si falla.
- [ ] Si fraude da `allow`, invoca al banco con el cliente boto3 configurado con `read_timeout = BANK_TIMEOUT_MS`. Si hay timeout, el estado es `pending`.
- [ ] **Una sola transacción PG:** `UPDATE payments SET status=...` más `INSERT INTO outbox(...)` con el payload del evento.
- [ ] Después del commit, `sqs.send_message(QUEUE_EVENTS_URL, payload)` y, si funciona, `UPDATE outbox SET sent_at=now()`. Si SQS falla, **no** se devuelve error al cliente: el relay de P3 lo publicará.
- [ ] Si la BD no está disponible, responde **503** con `Retry-After: 5` y cuerpo `service_unavailable`. La key de idempotencia se libera (se borra el ítem `in_progress`) para que el reintento funcione.
- [ ] `GET` lee de la BD primaria. Si no existe, responde 404.
- [ ] Logs JSON en cada paso con `trace_id`. El `trace_id` viaja en el header y en el evento.

## Cómo trabajar sin esperar a nadie
- Levanta tu propio entorno: `docker run -p 4566:4566 -v /var/run/docker.sock:/var/run/docker.sock floci/floci:<versión>` y `docker run -p 5432:5432 -e POSTGRES_PASSWORD=t5localpass postgres:16`. Aplica `contracts/schema.sql` y crea la tabla DynamoDB con la AWS CLI. Cuando P1 suba el compose (D1), cámbiate a él.
- Prueba `payment_api` **en local sin Lambda**: llama a `handler.handler(event_fake, None)` desde pytest con eventos proxy de ejemplo.
- Con `FRAUD_MODE=local` y `BANK_MODE=local` (solo para tests), importa las funciones de fraude y banco directamente en lugar de invocarlas, así no necesitas que estén desplegadas.
- No necesitas a P3: verifica que la fila de outbox y el mensaje en la cola existen y cumplen `events.schema.json`, usando `jsonschema` en el test.

## Definición de hecho
- Todos los casos de la tabla "Mapeo a estado final" de `internal-calls.md` tienen test en verde.
- Repetir la misma key 10 veces en paralelo produce **1** pago y **1** fila de outbox.
- Con Postgres detenido, la API responde 503 en menos de 3 s (sin colgarse hasta el timeout de API Gateway).

## Pruebas (`tests/p2_sync/`)
- Unitarias de fraude y banco.
- Integración de `payment_api` contra Floci y Postgres: happy path, declined, review, block, timeout, error de banco, replay, conflicto de hash, concurrencia de la misma key y BD caída.

## Chaos A: falla de una instancia (D6)
- [ ] `chaos/scenario_a.sh`:
  1. Lanza carga con `client/loadtest.py` (lo escribe P4; mientras no exista, usa un bucle de `curl` propio).
  2. Durante la carga, ejecuta `docker kill` sobre el contenedor de un `t5-payment-api` caliente (`docker ps --filter name=...`).
  3. Mide las peticiones fallidas, el tiempo hasta que llega la nueva instancia (cold start) y que **no hay pagos duplicados**: el cliente reintenta con la misma key.
- [ ] Análisis:
  - **Lambda:** el servicio reemplaza el entorno de ejecución y la petición en vuelo falla; la recuperación es el cold start medido.
  - **Producción (Fargate, D3):** health check del ALB cada 10 s con umbral N, el ECS reemplaza la task y el tiempo de arranque es el de la task.
  - **Pérdida de datos:** ninguna después del commit; antes del commit, el cliente reintenta gracias a la idempotencia.

## Informe
- **05 Revised Software Architecture:** definiciones de servicio actualizadas (qué cambió respecto al catálogo de la D2 en Payment Orchestrator, Fraud y Network Gateway), arquitectura de datos (DS-02 y DS-03 en el prototipo y problemas de consistencia encontrados) y los ADRs **D4-01 Fargate → Lambda en el prototipo** y **D4-02 Aurora fragmentado → una sola instancia RDS PG**, con contexto, decisión, consecuencias y cómo se volvería a la D3.
- **04a Scenario A** con la plantilla de escenario.

## Preguntas de defensa que debes dominar
¿Cómo evita la idempotencia un doble cobro si el cliente reintenta tras un timeout? ¿Por qué el pago y la fila de outbox van en la misma transacción? ¿Qué pasa si SQS cae justo después del commit? ¿Por qué un timeout del banco da `pending` y no `failed`? ¿Qué hace el fallback de fraude y qué riesgo acepta?
