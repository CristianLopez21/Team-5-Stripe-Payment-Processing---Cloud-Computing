# 6. Dashboard

Interfaz web local para **ver todo el prototipo de forma visual**: la arquitectura con contadores
en vivo, crear pagos, correr los casos del contrato, seguir un pago por cada componente, revisar el
ledger y las colas, lanzar los escenarios de falla y las pruebas de carga, y graficar la evidencia.

- Código: [`prototype/dashboard/`](../prototype/dashboard/) — `server.py` (servidor) y `static/`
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
**◐ Tema** alterna claro/oscuro (por defecto sigue el sistema operativo).

## 6.4 Resumen

![Resumen](img/01-resumen.png)

- **Tarjetas:** pagos (y cuántos autorizados), outbox sin publicar, asientos del ledger (con y sin
  líneas), webhooks entregados/reintentando/fallidos, mensajes en colas y en DLQ.
- **Arquitectura en vivo:** el diagrama del prototipo con contadores reales en las colas, las DLQ,
  PostgreSQL y DynamoDB. Línea continua = llamada síncrona; discontinua = asíncrona. Un borde rojo
  marca algo que requiere atención (mensajes en una DLQ o ledger descuadrado). **Clic en un
  componente** lleva a su pestaña.
- **Pagos por estado:** barras por estado, cada una con su etiqueta e ícono.
- **Invariantes:** pagos contabilizados dos veces, diferencia del ledger, pagos atascados en
  `processing` más de 1 min, outbox sin publicar y mensajes en DLQ. Con ✓ todo está bien.

Se actualiza cada 3 s: ideal para dejarlo abierto mientras corre un escenario de falla.

## 6.5 Crear pago

![Crear pago](img/02-crear-pago.png)

1. Elige un **caso predefinido** (aprobado, rechazada, error del banco, timeout, revisión por token
   o por monto, bloqueo, inválido). Debajo aparece la respuesta esperada.
2. Ajusta vendedor, moneda, monto o token si quieres.
3. La **Idempotency-Key** se genera sola; *Nueva* crea otra. *Enviar sin Idempotency-Key* prueba
   el 400.
4. **Enviar pago.** A la derecha: código HTTP, estado, `Idempotent-Replayed`, decisión de fraude
   (marca si se usó la política de respaldo), `trace_id`, cuerpo JSON y cabeceras.
5. **Reenviar igual (replay)** manda la misma petición con la misma key: debe responder igual con
   `Idempotent-Replayed: true`. Cambia el monto y reenvía para ver el 409.
6. *Equivalente con curl* muestra el comando para reproducirlo en la terminal.
7. **Ver traza completa →** abre el pago en *Pagos y trazas*.

El historial de la sesión lista cada petición; ↺ marca los replays.

## 6.6 Casos

![Casos](img/03-casos.png)

**Ejecutar todos** corre 14 casos contra la API real, en orden, y compara cada respuesta con el
contrato:

| # | Caso | Esperado |
|---|---|---|
| 1 | Pago aprobado | 201 · `authorized` |
| 2 | Reintento con la misma key | 201 · `Idempotent-Replayed: true` · mismo `payment_id` |
| 3 | Misma key, otro cuerpo | 409 · `idempotency_conflict` |
| 4 | Tarjeta rechazada | 402 · `card_declined` |
| 5 | Error del banco | 402 · `bank_error` |
| 6 | Timeout del banco | 201 · `pending` |
| 7 | Revisión por token | 201 · `requires_review` |
| 8 | Revisión por monto (500 000) | 201 · `requires_review` |
| 9 | Bloqueo por fraude (1 000 000) | 402 · `fraud_blocked` |
| 10 | Cuerpo inválido | 400 · `invalid_request` |
| 11 | Sin Idempotency-Key | 400 · `invalid_request` |
| 12 | Consultar el pago aprobado | 200 · mismo estado |
| 13 | Consultar un pago inexistente | 404 · `not_found` |
| 14 | Camino asíncrono del pago aprobado | outbox publicado · 1 asiento con líneas · webhook `delivered` |

El caso 14 consulta la traza cada 2 s hasta 90 s. Al final aparece "N de 14 casos pasan". Cada
`payment_id` es un enlace a su traza.

## 6.7 Pagos y trazas

![Traza](img/04-traza.png)

A la izquierda, los últimos 200 pagos (filtrables por estado), con cuántos eventos se publicaron y
cuántos asientos tienen. Al hacer clic, o al pegar un `payment_id` en *Buscar*, la derecha
muestra la **traza** en cinco pasos:

1. **API síncrona:** `payment_id`, `trace_id`, decisión y puntaje de fraude, referencia del banco,
   tiempo entre creación y actualización.
2. **Outbox:** el evento, si ya se publicó en SQS y cuánto después del commit (o "pendiente: lo
   publicará el outbox relay").
3. **Ledger:** el asiento, cuándo se registró y sus líneas débito/crédito (los eventos no
   autorizados dejan un asiento auditable sin líneas).
4. **Webhook:** estado de la entrega (`delivered`, `retrying`, `failed`), intentos, último código
   HTTP, endpoint y firma `t=…,v1=…`.
5. **Logs:** todas las líneas de las 6 Lambdas que mencionan el `payment_id` o el `trace_id`, en
   orden.

Cada paso tiene un círculo verde si está completo y ámbar si falta. *Recargar* vuelve a consultar
(útil mientras el evento viaja por las colas).

## 6.8 Ledger

![Ledger](img/05-ledger.png)

Σ débitos, Σ créditos y la diferencia (debe ser 0,00 con ✓ balanceado); saldo por cuenta
(`buyer_funds_receivable`, `seller_payable:<seller>`) y los últimos 30 asientos con sus líneas.

## 6.9 Colas y webhooks

![Colas](img/06-colas.png)

- Una tarjeta por cola: visibles, en vuelo, con retraso, y una **mini-gráfica** de la profundidad
  de los últimos ~5 min (se refresca cada 2 s mientras la pestaña está abierta). Las DLQ se marcan
  en rojo si tienen mensajes.
- **Acciones:** invocar el outbox relay, *redrive* de cada DLQ a su cola y `floci.py status`. La
  salida aparece en *Ejecutar*.
- **Entregas de webhooks:** las 100 más recientes de `t5-webhook-deliveries`.

## 6.10 Ejecutar

![Ejecutar](img/07-ejecutar-carga.png)

Lanza trabajos de la lista permitida; solo uno a la vez. La **consola** muestra el comando exacto
(con sus variables) y la salida en vivo; *Detener* manda SIGTERM al grupo de procesos.

| Trabajo | Comando equivalente | Duración aprox. |
|---|---|---|
| Demo de extremo a extremo | `python3 client/demo.py` | 5-10 s |
| Escenarios funcionales (CLI) | `python3 client/scenarios.py` | ~10 s |
| Verificar infraestructura | `python3 tests/p1_infra/check_resources.py` | ~5 s |
| Pruebas unitarias P2 / P3 / P4 | `python3 -m unittest discover -s tests/<carpeta> -v` | segundos |
| Escenario A | `PRE_S=10 POST_S=30 RATE=4 bash chaos/scenario_a.sh` | ~45 s |
| Escenario B | `DOWN_S=30 PRE_S=10 POST_S=40 RATE=2 bash chaos/scenario_b.sh` | ~1.5 min |
| Escenario C | `DOWN_S=180 PRE_S=15 POST_S=90 RATE=3 bash chaos/scenario_c.sh` | ~5-6 min |
| Prueba de carga | `client/.venv/bin/python client/loadtest.py --rps … --duration … --concurrency … --retry` | lo que pidas |

Los parámetros de cada tarjeta se limitan a rangos seguros (por ejemplo, `DOWN_S` de C entre 30 y
300 s). Los escenarios A, B y C escriben su evidencia en `delivery_4/evidence/chaos-*/<fecha>/`,
igual que `make chaos-*`; el enlace *ver evidencia* abre esa carpeta en la pestaña Evidencia. La
prueba de carga guarda el CSV en `prototype/build/dashboard/` (ignorado por git) y, al terminar,
lo grafica debajo de la consola con p50/p95/p99, tasa de éxito y throughput.

> Los escenarios de falla detienen contenedores de verdad (`docker kill`, `docker stop`). Mientras
> corren, el resto del dashboard mostrará errores: es lo esperado. Abre el **Resumen** en otra
> pestaña del navegador para ver las colas crecer y vaciarse.

## 6.11 Evidencia

![Evidencia C](img/08-evidencia-c-colas.png)

A la izquierda, todos los archivos de `delivery_4/evidence/` y de las cargas lanzadas desde el
dashboard, agrupados por carpeta y con filtro de texto. A la derecha, el visor:

- **CSV de peticiones** (`requests.csv` de A y C, `probe.csv` de B, `loadtest-*.csv`): estadísticas
  (peticiones, % de éxito, p50/p95/p99, máximo, throughput, códigos) y un diagrama de dispersión de
  latencia (o de intentos por petición) en el tiempo, coloreado por resultado: verde 2xx, ámbar
  4xx, rojo 5xx o sin respuesta. En la sonda de B el **404 cuenta como respuesta válida**.
- **`queue_depth.csv` de C:** las cuatro colas en el tiempo.
- La **banda gris** marca la ventana de falla, leída del `events.log` de la misma corrida.
- Pasa el mouse por los puntos o líneas para ver el detalle. *Tabla* muestra las filas crudas.
- Los `.txt`, `.log` y `.md` se muestran como texto; los `.png`, como imagen.

![Evidencia B](img/09-evidencia-b-sonda.png)

## 6.12 Logs

![Logs](img/11-logs.png)

Elige la función, el periodo (10 min a 24 h) y un texto opcional (por ejemplo un `trace_id`).
Cada línea JSON se muestra compacta: hora, nivel, función, mensaje y los campos restantes.
**Seguir** recarga cada 3 s.

## 6.13 Tema oscuro

![Tema oscuro](img/12-tema-oscuro.png)

## 6.14 Problemas frecuentes

| Síntoma | Causa y solución |
|---|---|
| "dashboard sin conexión" | `make dashboard` no está corriendo. |
| Píldoras en rojo y errores en Resumen | El entorno está abajo: `./setup.sh`. |
| `Address already in use` | El puerto 8090 está ocupado: `DASHBOARD_PORT=9000 make dashboard`. |
| "ya hay un trabajo en curso" | Solo se ejecuta un trabajo a la vez; espera o pulsa *Detener*. |
| La prueba de carga falla con `No module named httpx` | Crea `client/.venv` ([Instalación §3.4](03-instalacion.md#34-cliente-de-prueba-y-pruebas-unitarias)). |
| La primera petición tarda ~20 s | Arranque en frío de las Lambdas; las siguientes tardan milisegundos. |
| La traza no muestra logs | Los logs aparecen unos segundos después; pulsa *Recargar*. |

Siguiente: [Guía de demostración y defensa](07-guia-de-defensa.md).
