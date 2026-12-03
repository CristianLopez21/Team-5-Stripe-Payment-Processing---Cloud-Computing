# 6. Dashboard

Interfaz web local para **ver todo el prototipo de forma visual**: la arquitectura con contadores
en vivo, crear pagos, correr los casos del contrato, seguir un pago por cada componente, revisar el
ledger y las colas, lanzar los escenarios de falla y las pruebas de carga, y graficar la evidencia.

- Código: [`prototype/dashboard/`](../../prototype/dashboard/) — `server.py` (servidor) y `static/`
  (HTML, CSS y JavaScript).
- **Sin dependencias**: solo la biblioteca estándar de Python y JavaScript del navegador; no hay
  `npm install`, ni CDN, ni paso de compilación. Funciona sin internet.

## 6.1 Arrancarlo

```bash
cd prototype
./setup.sh            # si el entorno no está arriba
make dashboard        # → T5 dashboard on http://127.0.0.1:8090
```

Abre `http://127.0.0.1:8090`. Para otro puerto: `DASHBOARD_PORT=9000 make dashboard`. Se detiene
con `Ctrl+C` (si hay un trabajo corriendo, también lo detiene).

> El servidor solo escucha en `127.0.0.1` y únicamente ejecuta la lista fija de trabajos de la
> sección 6.10; no acepta comandos arbitrarios. Los archivos de evidencia se leen en modo solo
> lectura y solo dentro de `delivery_4/evidence/` y `prototype/build/dashboard/`.

## 6.2 Cómo funciona por dentro

```mermaid
flowchart LR
    NAV["Navegador<br/>static/index.html · app.js · charts.js"] -->|"fetch /api/*"| SRV["dashboard/server.py<br/>127.0.0.1:8090"]
    SRV -->|"POST/GET /v1/payments"| APIGW["API Gateway (Floci)"]
    SRV -->|"SQS · DynamoDB · CloudWatch Logs · Lambda Invoke"| FLOCI["Floci :4566"]
    SRV -->|"docker exec t5-postgres psql"| PG[("PostgreSQL")]
    SRV -->|"subprocess (lista fija)"| JOBS["demo · scenarios · tests<br/>chaos A/B/C · loadtest · relay · redrive"]
    SRV -->|"solo lectura"| EV["delivery_4/evidence/<br/>prototype/build/dashboard/"]
```

| Endpoint | Para qué |
|---|---|
| `GET /api/health` | Estado de Floci, PostgreSQL, API y receptor de webhooks. |
| `GET /api/overview` | Pagos por estado, outbox, asientos, invariantes, colas, webhooks y funciones. |
| `POST /api/payments` | Proxy a `POST /v1/payments` (con o sin `Idempotency-Key`). |
| `GET /api/payments` · `/api/payments/<id>` · `/api/payments/<id>/trace` | Lista, consulta y traza completa de un pago. |
| `GET /api/ledger` · `/api/queues` · `/api/webhooks` · `/api/logs` | Ledger, colas, entregas y logs. |
| `POST /api/invoke` | Invoca una de las 6 Lambdas. |
| `POST /api/jobs` · `GET /api/jobs/current` · `POST /api/jobs/stop` | Lanza, sigue y detiene trabajos. |
| `GET /api/evidence` · `/api/evidence/file` · `/api/evidence/raw` | Lista y lee la evidencia. |

## 6.3 Barra superior

Cuatro píldoras: **Floci :4566**, **PostgreSQL**, **API Gateway** y **Webhook :8080**. Verde =
responde; rojo = no responde (normalmente falta `./setup.sh`). Se revisan cada 15 s. El botón
**◐ Theme** alterna claro/oscuro (por defecto sigue el sistema operativo).

## 6.4 Overview

![Overview](../img/01-overview.png)

- **Tarjetas:** *Payments* (y cuántos autorizados), *Unsent outbox*, *Ledger journals* (con y sin
  líneas), *Webhooks delivered* (con reintentando y fallidos), *Messages in queues* y
  *Messages in DLQs*.
- **Live architecture:** el diagrama del prototipo con contadores reales en las colas, las DLQ,
  PostgreSQL y DynamoDB. Línea continua = llamada síncrona (*synchronous*); discontinua = asíncrona
  (*asynchronous*). Un borde rojo (*needs attention*) marca algo que requiere atención (mensajes en
  una DLQ o ledger descuadrado). **Clic en un componente** lleva a su pestaña.
- **Payments by status:** barras por estado, cada una con su etiqueta e ícono.
- **Invariants:** pagos contabilizados dos veces (*Payments posted twice*), diferencia del ledger
  (*Ledger balanced*), pagos atascados en `processing` más de 1 min, outbox sin publicar (*Unsent
  outbox*) y mensajes en las DLQ (*Messages in the DLQs*). Con ✓ todo está bien.

Se actualiza cada 3 s: ideal para dejarlo abierto mientras corre un escenario de falla.

## 6.5 Create payment

![Create payment](../img/02-create-payment.png)

1. Elige un caso en **Preset case** (*Approved*, *Card declined*, *Bank error*, *Bank timeout*,
   *Manual review (token)*, *Review by amount*, *Fraud block*, *Invalid request*). Debajo aparece la
   respuesta esperada (*Expected*).
2. Ajusta vendedor (*Seller*), moneda (*Currency*), monto (*Amount*) o token (*Card token*) si quieres.
3. La **Idempotency-Key** se genera sola; *New* crea otra. La casilla *Send without Idempotency-Key*
   prueba el 400.
4. **Send payment.** A la derecha: código HTTP, estado, `Idempotent-Replayed`, decisión de fraude
   (marca si se usó la política de respaldo), `trace_id`, cuerpo JSON y cabeceras.
5. **Resend same (replay)** manda la misma petición con la misma key: debe responder igual con
   `Idempotent-Replayed: true`. Cambia el monto y reenvía para ver el 409.
6. *curl equivalent* muestra el comando para reproducirlo en la terminal.
7. **View full trace →** abre el pago en la pestaña *Payments & traces*.

El historial de la sesión (*Session history*) lista cada petición; ↺ marca los replays.

## 6.6 Cases

![Cases](../img/03-cases.png)

**Run all** corre 14 casos contra la API real, en orden, y compara cada respuesta con el
contrato:

| # | Caso (nombre en la interfaz) | Qué comprueba | Esperado |
|---|---|---|---|
| 1 | Approved payment | Pago aprobado | 201 · `authorized` |
| 2 | Retry with the same key (replay) | Reintento con la misma key | 201 · `Idempotent-Replayed: true` · mismo `payment_id` |
| 3 | Same key, different body | Misma key, otro cuerpo | 409 · `idempotency_conflict` |
| 4 | Card declined | Tarjeta rechazada | 402 · `card_declined` |
| 5 | Bank error | Error del banco | 402 · `bank_error` |
| 6 | Bank timeout | Timeout del banco | 201 · `pending` |
| 7 | Review by token | Revisión por token | 201 · `requires_review` |
| 8 | Review by amount (500,000) | Revisión por monto | 201 · `requires_review` |
| 9 | Fraud block (1,000,000) | Bloqueo por fraude | 402 · `fraud_blocked` |
| 10 | Invalid body (no token) | Cuerpo inválido | 400 · `invalid_request` |
| 11 | No Idempotency-Key | Sin Idempotency-Key | 400 · `invalid_request` |
| 12 | Get the approved payment | Consultar el pago aprobado | 200 · mismo estado |
| 13 | Get a missing payment | Consultar un pago inexistente | 404 · `not_found` |
| 14 | Async path of the approved payment | Camino asíncrono del pago aprobado | outbox publicado · 1 asiento con líneas · webhook `delivered` |

El caso 14 consulta la traza cada 2 s hasta 90 s. Al final aparece "N of 14 cases pass" y cada fila muestra *PASS* o *FAIL*. Cada
`payment_id` es un enlace a su traza.

## 6.7 Payments & traces

![Payment trace](../img/04-trace.png)

A la izquierda, los últimos 200 pagos (filtrables por estado), con cuántos eventos se publicaron y
cuántos asientos tienen. Al hacer clic, o al pegar un `payment_id` y pulsar *Search*, la derecha
muestra la **traza** (*Payment trace*) en cinco pasos:

1. **API síncrona:** `payment_id`, `trace_id`, decisión y puntaje de fraude, referencia del banco,
   tiempo entre creación y actualización.
2. **Outbox:** el evento, si ya se publicó en SQS y cuánto después del commit (o "*pending*: the outbox
   relay will publish it").
3. **Ledger:** el asiento, cuándo se registró y sus líneas débito/crédito (los eventos no
   autorizados dejan un asiento auditable sin líneas).
4. **Webhook:** estado de la entrega (`delivered`, `retrying`, `failed`), intentos, último código
   HTTP, endpoint y firma `t=…,v1=…`.
5. **Logs:** todas las líneas de las 6 Lambdas que mencionan el `payment_id` o el `trace_id`, en
   orden.

Cada paso tiene un círculo verde si está completo y ámbar si falta. *Reload* vuelve a consultar
(útil mientras el evento viaja por las colas).

## 6.8 Ledger

![Ledger](../img/05-ledger.png)

Las tarjetas *Σ debits*, *Σ credits* y *Difference* (debe ser 0.00 con *✓ balanced*); el saldo por
cuenta (*Balances by account*: `buyer_funds_receivable`, `seller_payable:<seller>`) y los últimos 30
asientos con sus líneas (*Latest journals*).

## 6.9 Queues & webhooks

![Queues & webhooks](../img/06-queues.png)

- Una tarjeta por cola: visibles, en vuelo (*in flight*), con retraso (*delayed*), y una **mini-gráfica** de la profundidad
  de los últimos ~5 min (se refresca cada 2 s mientras la pestaña está abierta). Las DLQ se marcan
  en rojo si tienen mensajes.
- **Actions:** *Invoke outbox relay*, *Redrive DLQ payment-events*, *Redrive DLQ notifications* y
  *Status (floci.py status)*. La salida aparece en la pestaña *Run*.
- **Webhook deliveries:** las 100 más recientes de `t5-webhook-deliveries`.

## 6.10 Run

![Run](../img/07-run-load-test.png)

Lanza trabajos de la lista permitida; solo uno a la vez. La **consola** (*Console*) muestra el comando exacto
(con sus variables) y la salida en vivo; *Stop* manda SIGTERM al grupo de procesos.

| Trabajo (tarjeta en la interfaz) | Comando equivalente | Duración aprox. |
|---|---|---|
| End-to-end demo | `python3 client/demo.py` | 5-10 s |
| Functional scenarios (CLI) | `python3 client/scenarios.py` | ~10 s |
| Check infrastructure | `python3 tests/p1_infra/check_resources.py` | ~5 s |
| P2 unit tests / P3 unit tests / P4 client tests | `python3 -m unittest discover -s tests/<carpeta> -v` | segundos |
| Scenario A · instance failure | `PRE_S=10 POST_S=30 RATE=4 bash chaos/scenario_a.sh` | ~45 s |
| Scenario B · AZ failure | `DOWN_S=30 PRE_S=10 POST_S=40 RATE=2 bash chaos/scenario_b.sh` | ~1.5 min |
| Scenario C · database outage | `DOWN_S=180 PRE_S=15 POST_S=90 RATE=3 bash chaos/scenario_c.sh` | ~5-6 min |
| Load test | `client/.venv/bin/python client/loadtest.py --rps … --duration … --concurrency … --retry` | lo que pidas |

Los parámetros de cada tarjeta se limitan a rangos seguros (por ejemplo, `DOWN_S` de C entre 30 y
300 s). Los escenarios A, B y C escriben su evidencia en `delivery_4/evidence/chaos-*/<fecha>/`,
igual que `make chaos-*`; el enlace *view evidence* abre esa carpeta en la pestaña *Evidence*. La
prueba de carga guarda el CSV en `prototype/build/dashboard/` (ignorado por git) y, al terminar,
lo grafica debajo de la consola con p50/p95/p99, tasa de éxito y throughput.

> Los escenarios de falla detienen contenedores de verdad (`docker kill`, `docker stop`). Mientras
> corren, el resto del dashboard mostrará errores: es lo esperado. Abre **Overview** en otra
> pestaña del navegador para ver las colas crecer y vaciarse.

## 6.11 Evidence

![Evidencia del escenario C](../img/08-evidence-c-queues.png)

A la izquierda, todos los archivos de `delivery_4/evidence/` y de las cargas lanzadas desde el
dashboard, agrupados por carpeta y con filtro de texto (*Files*). A la derecha, el visor (*Viewer*):

- **CSV de peticiones** (`requests.csv` de A y C, `probe.csv` de B, `loadtest-*.csv`): estadísticas
  (peticiones, % de éxito, p50/p95/p99, máximo, throughput, códigos) y un diagrama de dispersión de
  latencia (o de intentos por petición) en el tiempo, coloreado por resultado: verde 2xx, ámbar
  4xx, rojo 5xx o sin respuesta. En la sonda de B el **404 cuenta como respuesta válida**.
- **`queue_depth.csv` de C:** las cuatro colas en el tiempo.
- La **banda gris** marca la ventana de falla, leída del `events.log` de la misma corrida; su
  etiqueta es *database down* (C), *AZ down* (B) o *container terminated* (A).
- Pasa el mouse por los puntos o líneas para ver el detalle. *Table (first 300 rows)* muestra las filas crudas.
- Los `.txt`, `.log` y `.md` se muestran como texto; los `.png`, como imagen.

![Evidencia del escenario B](../img/09-evidence-b-probe.png)

## 6.12 Logs

![Logs](../img/11-logs.png)

Elige la función, el periodo (10 min a 24 h) y un texto opcional (por ejemplo un `trace_id`).
Cada línea JSON se muestra compacta: hora, nivel, función, mensaje y los campos restantes.
*Load* carga las líneas y la casilla **Follow** recarga cada 3 s.

## 6.13 Tema oscuro (*Theme*)

![Tema oscuro](../img/12-dark-theme.png)

## 6.14 Problemas frecuentes

| Síntoma | Causa y solución |
|---|---|
| "dashboard offline" | `make dashboard` no está corriendo. |
| Píldoras en rojo y errores en *Overview* | El entorno está abajo: `./setup.sh`. |
| `Address already in use` | El puerto 8090 está ocupado: `DASHBOARD_PORT=9000 make dashboard`. |
| "a job is already running" | Solo se ejecuta un trabajo a la vez; espera o pulsa *Stop*. |
| La prueba de carga falla con `No module named httpx` | Crea `client/.venv` ([Instalación §3.4](03-instalacion.md#34-cliente-de-prueba-y-pruebas-unitarias)). |
| La primera petición tarda ~20 s | Arranque en frío de las Lambdas; las siguientes tardan milisegundos. |
| La traza no muestra logs | Los logs aparecen unos segundos después; pulsa *Reload*. |

Siguiente: [Guía de demostración y defensa](07-guia-de-defensa.md).
