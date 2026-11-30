# P3: Camino asíncrono (outbox relay, ledger y webhooks)

**Objetivo.** Implementar todo lo que ocurre después de que existe una fila en `outbox` o un mensaje en `t5-payment-events`: garantizar que cada evento se publique, que el ledger lo registre exactamente una vez y balanceado, y que el vendedor reciba su webhook firmado.

## Archivos que posees (solo tú los editas)
- `prototype/src/outbox_relay/**`, `src/ledger_worker/**`, `src/webhook_worker/**`
- `prototype/chaos/scenario_c.sh`
- `prototype/tests/p3_async/**`
- `delivery_4/report/sections/04c-scenario-c.tex` y `05b-revised-communication.tex`
- Puedes **importar** `src/common/` (de P2), pero no editarlo. Si `common` aún no existe el D1, crea `src/<tu_fn>/_db.py` y cámbiate después.

## Contratos
- **Consumes:** filas de `outbox` y mensajes de `t5-payment-events` (`schema.sql` y `events.schema.json`), y las variables de entorno de `resources.md`.
- **Produces:** `ledger_journals`, `ledger_entries` y `processed_events` (`schema.sql`), mensajes en `t5-notifications` (evento más `ledger_journal_id`) e ítems en `t5-webhook-deliveries`.

## Entregables (checklist)

### `outbox_relay` (D1–D2)
- [ ] `SELECT ... FROM outbox WHERE sent_at IS NULL AND created_at < now() - OUTBOX_MIN_AGE_S LIMIT 100 FOR UPDATE SKIP LOCKED`.
- [ ] Publica cada `payload` en `t5-payment-events` (en lotes de 10), hace `UPDATE sent_at = now()` e incrementa `attempts`.
- [ ] Si la BD no responde, termina con un error que quede en el log. La siguiente ejecución reintenta, así que no se pierde nada.
- [ ] Nota para el informe: el relay puede publicar duplicados (si cae entre el publish y el update). Por eso el consumidor deduplica.

### `ledger_worker` (D1–D3)
- [ ] Handler SQS que procesa un batch y devuelve `{"batchItemFailures": [...]}` con los mensajes que fallaron (**fallos parciales**).
- [ ] Por cada mensaje, valida contra `events.schema.json`.
- [ ] En **una transacción**:
  1. `INSERT INTO processed_events(consumer,event_id) ... ON CONFLICT DO NOTHING`. Si no insertó, es un duplicado: se hace ack y se registra en el log.
  2. Según `event_type`, construye el asiento:
     - `payment.authorized`: D `buyer_funds_receivable` / C `seller_payable:<seller_id>` por `amount_minor`.
     - `payment.failed`, `payment.pending` y `payment.requires_review`: se registra un journal sin entradas, o se omite. **Decídanlo en el Día 0 y anótenlo.**
  3. `INSERT ledger_journals` + `INSERT ledger_entries`. El trigger diferido garantiza que débitos = créditos.
- [ ] Después del commit, publica en `t5-notifications` el evento con `ledger_journal_id`.
- [ ] Si la BD está caída, el mensaje falla, vuelve a la cola tras la visibilidad (60 s) y después de 5 intentos pasa a la DLQ.
- [ ] Script `scripts`/README propio de **redrive** de la DLQ (`aws sqs start-message-move-task`, o un script que haga receive → send).

### `webhook_worker` (D2–D3)
- [ ] Por cada mensaje, construye el cuerpo del webhook y la firma `t=<ts>,v1=HMAC_SHA256(WEBHOOK_SECRET, f"{ts}.{body}")`, y hace POST a `WEBHOOK_ENDPOINT` con timeout de 2 s.
- [ ] Si recibe 2xx, guarda `delivered`. Si recibe un error, guarda `retrying` y devuelve el mensaje como fallo (SQS reintenta). El backoff se logra con `ChangeMessageVisibility` exponencial según `ApproximateReceiveCount`.
- [ ] Registra cada intento en `t5-webhook-deliveries`.
- [ ] Incluye una función `verify_signature()` y un test, para mostrar cómo verificaría el vendedor la firma.

## Cómo trabajar sin esperar a nadie
- **No necesitas la API de P2.** Inyecta eventos así:
  - `aws --endpoint-url http://localhost:4566 sqs send-message --queue-url ... --message-body file://tests/p3_async/fixtures/authorized.json`
  - Para el relay, inserta filas de `outbox` a mano con `psql` (con un `payments` de prueba por la FK).
- Prueba los handlers en local llamando a `handler.handler({"Records":[...]}, None)` desde pytest.
- Mientras P1 no tenga el compose, usa `docker run` de Floci y `postgres:16` sueltos y aplica `contracts/schema.sql`.

## Definición de hecho
- Enviar el mismo evento 3 veces produce **1** journal.
- Ningún asiento queda desbalanceado: si se intenta insertar uno roto, la transacción falla (con test).
- Un mensaje venenoso, con un esquema inválido, termina en la DLQ tras 5 intentos sin bloquear al resto del batch.
- Con `WEBHOOK_ENDPOINT` caído, los reintentos llevan backoff y, al volver, se entrega.

## Pruebas (`tests/p3_async/`)
- `fixtures/*.json`, uno por tipo de evento, más uno inválido.
- Tests de dedup, balance, fallo parcial, DLQ, firma HMAC y relay (filas viejas sin enviar quedan enviadas).

## Chaos C: BD no disponible de 2 a 5 minutos (D6)
- [ ] `chaos/scenario_c.sh`:
  1. Arranca carga moderada.
  2. Ejecuta `docker stop` del Postgres y espera 180 s.
  3. Ejecuta `docker start`.
  4. Durante el corte registra cada 10 s:
     - las respuestas de la API (se esperan 503 con `Retry-After`);
     - `ApproximateNumberOfMessages` en las colas;
     - el tamaño de la DLQ.
  5. Al volver la BD, verifica tres cosas: que todo se drena, que no hay journals duplicados y que la cuenta de pagos `authorized` coincide con la de journals.
- [ ] Análisis:
  - **Detección:** timeout de conexión de 2 s en `common/db.py`.
  - **Producción (D3):** Aurora Multi-AZ con failover típico de unos 30 s (NFR-06), y RDS Proxy mantiene las conexiones.
  - **Escrituras:** se *rechazan* con 503 en el camino síncrono, se *encolan* en el asíncrono y **nunca se pierden en silencio**.
  - **RPO:** 0 para transacciones confirmadas (replicación síncrona del almacenamiento de Aurora).
  - **Mejoras propuestas y su costo:** RDS Proxy, reintentos con jitter en el cliente, y ajustar la visibilidad o `maxReceiveCount` para que un corte de 5 minutos no mande mensajes buenos a la DLQ.

## Informe
- **05b Revised Communication:** patrones síncrono y asíncrono revisados (qué aprendieron sobre el outbox con publicación directa más relay, at-least-once con dedup, fallos parciales del batch y DLQ) y los ADRs **D4-03 MSK → SQS en el prototipo** y **D4-04 outbox con relay programado en vez de Debezium CDC**.
- **04c Scenario C** con la plantilla de escenario.

## Preguntas de defensa que debes dominar
¿Por qué SQS entrega at-least-once y cómo garantizan efecto exactly-once en el ledger? ¿Qué pasa si el relay se cae entre publicar y marcar `sent_at`? ¿Cómo se garantiza que débitos = créditos? ¿Qué es un fallo parcial de batch y por qué evita reprocesar mensajes buenos? ¿Con `maxReceiveCount=5` y visibilidad de 60 s, sobrevive un corte de 5 minutos sin llenar la DLQ?
