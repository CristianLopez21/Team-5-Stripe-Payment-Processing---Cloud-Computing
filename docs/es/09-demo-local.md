# 9. Cómo hacer la demostración en local, paso a paso

Esta guía lleva de una máquina sin nada corriendo a la demostración completa del prototipo:
levantar todo con Docker, comprobar que funciona, mostrar un pago de punta a punta, correr las
pruebas y los escenarios de falla, y apagar el entorno. Todos los comandos se ejecutan desde la
carpeta `prototype/` salvo que se diga otra cosa.

> Todo lo que se ve en la demo corre en el emulador **Floci** sobre una sola máquina. Muestra
> el comportamiento de la arquitectura (idempotencia, outbox, ledger, reintentos, recuperación),
> no la latencia ni la capacidad de AWS.

![Prototipo desplegado sobre Floci](../../delivery_4/diagrams/prototype_slice.es.png)

---

## 9.1 Requisitos

| Herramienta | Versión | Para qué |
|---|---|---|
| Docker Engine + plugin Compose | Docker ≥ 24, Compose v2 | Floci, PostgreSQL, el receptor de webhooks y las Lambdas (cada una es un contenedor). |
| Python | 3.10 o superior | Scripts, cliente, pruebas y dashboard (biblioteca estándar). |
| `bash`, `make`, `curl`, `zip` | cualquiera | `setup.sh`, atajos y pruebas manuales. |
| Terraform | ≥ 1.6 (**opcional**) | Si no está instalado, los scripts usan la imagen `hashicorp/terraform:1.9.8`. |
| Navegador | cualquiera moderno | Dashboard y consola de Floci. |

Comprobaciones rápidas:

```bash
docker version --format '{{.Server.Version}}'   # debe responder sin sudo
docker compose version
python3 --version
```

Si `docker` pide `sudo`: `sudo usermod -aG docker $USER` y volver a iniciar sesión.

Puertos que deben estar libres: **4566** (Floci), **5432** (PostgreSQL), **8080** (receptor de
webhooks) y **8090** (dashboard). Para ver si algo los ocupa:

```bash
ss -ltnp | grep -E ':(4566|5432|8080|8090) '
```

La primera vez se descargan las imágenes de Floci, PostgreSQL, Python y la imagen base de Lambda
(en total cerca de 2 GB): conviene hacerlo con buena conexión y antes del día de la presentación.

---

## 9.2 Levantar todo

```bash
git clone https://github.com/CristianLopez21/Team-5-Stripe-Payment-Processing---Cloud-Computing.git
cd Team-5-Stripe-Payment-Processing---Cloud-Computing/prototype
./setup.sh
```

`setup.sh` tarda 2-3 minutos la primera vez y ~1 minuto después. Hace, en orden:

![Lo que hace setup.sh](../../delivery_4/diagrams/setup_pipeline.es.png)

1. Revisa las dependencias (`docker`, `python3`, `zip`, `curl`; Terraform o Docker para correrlo).
2. `docker compose up -d`: arranca tres contenedores en la red `t5-net`:
   - `t5-floci`: el emulador de AWS en `localhost:4566`.
   - `t5-postgres`: PostgreSQL 16 (usuario `t5app`, base `payments`).
   - `t5-webhook-receiver`: el endpoint del vendedor en `localhost:8080`.
3. Aplica `contracts/schema.sql` (tablas de pagos, outbox, ledger y el trigger de partida doble).
4. Empaqueta cada `src/<función>/` en `build/<función>.zip`.
5. `terraform apply`: crea los 42 recursos (API Gateway `t5api`, 6 Lambdas, 4 colas SQS, 2 tablas
   DynamoDB, la regla de EventBridge, roles IAM y mapeos de eventos).
6. Escribe `.env.generated` con la URL de la API y los datos de conexión.
7. Hace una prueba de humo: un `GET` de un pago inexistente que **debe** responder 404.

El final correcto se ve así:

```
✓ API responded HTTP 404: {"error":{"code":"not_found",...}}
Done. API: http://localhost:4566/restapis/t5api/dev/_user_request_
```

Para ver los contenedores:

```bash
docker ps --format 'table {{.Names}}\t{{.Status}}'
```

Deben aparecer `t5-floci` y `t5-postgres` como `healthy` y `t5-webhook-receiver` como `Up`.
Cuando llegan pagos aparecen además contenedores `floci-aws-t5-…`: son las Lambdas.

---

## 9.3 Comprobar que todo funciona

```bash
make test-infra      # 26 comprobaciones de los recursos contra contracts/resources.md
make status          # profundidad de colas, mensajes en vuelo, DLQ y funciones desplegadas
```

`make test-infra` debe terminar con `✓ all contract infrastructure is deployed`.

Cargar las variables del entorno en la terminal (hace falta en cada terminal nueva):

```bash
set -a; source .env.generated; set +a
echo "$API_BASE_URL"     # http://localhost:4566/restapis/t5api/dev/_user_request_
```

---

## 9.4 Calentar las Lambdas antes de presentar

La primera invocación de cada Lambda tarda ~20 s porque Floci crea su contenedor (arranque en
frío). Para que eso no pase en vivo, ejecutar una vez antes:

```bash
make demo                     # un pago de punta a punta: calienta payment-api, fraude, banco, ledger y webhook
python3 client/scenarios.py   # los 8 casos del contrato: calienta el resto
```

Después de esto las peticiones responden en ~150-250 ms.

---

## 9.5 Abrir el dashboard y la consola

En una terminal aparte (se queda corriendo):

```bash
make dashboard               # http://127.0.0.1:8090
```

Abrir en el navegador:

- <http://127.0.0.1:8090>: el dashboard del prototipo (en inglés, como toda la interfaz).
- <http://localhost:4566/_floci/ui>: la consola de Floci con colas, tablas y funciones.

![Dashboard, pestaña Overview](../img/01-overview.png)

En la barra superior, los cuatro indicadores (**Floci :4566**, **PostgreSQL**, **API Gateway**,
**Webhook :8080**) deben estar en verde. Si alguno está en rojo, ver la sección 9.12.

Para la presentación conviene tener dos pestañas: una fija en **Overview** (los contadores se
actualizan cada 3 s) y otra para trabajar.

---

## 9.6 Guion de la demostración (8-10 minutos)

| Min | Qué hacer | Dónde | Qué decir |
|---|---|---|---|
| 0-1 | Mostrar la arquitectura en vivo | **Overview** → *Live architecture* | "Esto es UC-01 completo: API Gateway, 6 Lambdas, 2 colas con DLQ, 2 tablas DynamoDB y PostgreSQL, creado por Terraform sobre Floci." |
| 1-3 | Crear un pago aprobado y abrir su traza | **Create payment** → *Send payment* → *View full trace →* | "El pago y su evento se guardan en la misma transacción. En menos de un segundo está en el ledger con débito y crédito, y el vendedor recibió un webhook firmado." |
| 3-4 | Repetir el mismo pago | **Create payment** → *Resend same (replay)* | "Reintentar nunca cobra dos veces: misma respuesta y `Idempotent-Replayed: true`." |
| 4 | Misma key con otro monto | Cambiar *Amount* y volver a usar la misma key | "Reusar la key para otra cosa responde 409." |
| 4-5 | Correr los casos del contrato | **Cases** → *Run all* | "Cada regla del contrato contra la API real: rechazos, fraude, timeout del banco, validación. 14 de 14." |
| 5-6 | Ver el ledger | **Ledger** | "Σ débitos = Σ créditos; un trigger de la base rechaza cualquier asiento desbalanceado." |
| 6-8 | Escenario A en vivo | **Run** → *Scenario A · instance failure* → *Run*; mirar **Overview** en la otra pestaña | "Matamos la instancia con pagos en vuelo: todas las respuestas son 201, 0 duplicados." |
| 8-9 | Escenario C desde la evidencia | **Evidence** → `chaos-c/…/queue_depth.csv` | "3 minutos sin base de datos: la API responde 503 en vez de perder pagos; al volver, la cola sube y se vacía sola. 825 pagos, 825 asientos." |
| 9-10 | Cerrar | **Overview** | "Las invariantes siguen en cero: ningún pago contabilizado dos veces, ningún evento perdido, DLQ vacías." |

Frase de entrada sugerida:

> "Esto corre en local sobre Floci, no en AWS. Voy a crear un pago, seguirlo hasta el ledger y el
> webhook, y después romper una instancia en medio de la carga."

### Detalle de cada paso en el dashboard

**Crear un pago.** En **Create payment**, el selector *Preset case* llena el formulario con cada
caso (aprobado, rechazado, revisión, bloqueo, timeout del banco, error del banco, inválido). La
*Idempotency-Key* se genera sola; *New* crea otra. *Send payment* muestra la respuesta, los
encabezados y el `curl` equivalente en *curl equivalent*.

**Seguir un pago.** *View full trace →* (o **Payments & traces** y clic en un pago) muestra en
orden: la fila en `payments`, la fila en `outbox` con su `sent_at`, el journal y sus líneas en el
ledger, el registro en `t5-webhook-deliveries` y las líneas de log de cada Lambda con el mismo
`trace_id`.

**Tokens de prueba** (para el formulario o `curl`):

| Token / monto | Resultado esperado |
|---|---|
| `tok_visa_approved` | 201 `authorized` |
| `tok_card_declined` | 402 `failed`, `card_declined` |
| `tok_bank_error` | 402 `failed`, `bank_error` |
| `tok_bank_timeout` | 201 `pending` |
| `tok_review` o monto ≥ 500 000 | 201 `requires_review` |
| monto ≥ 1 000 000 | 402 `failed`, `fraud_blocked` |
| sin `Idempotency-Key` o cuerpo inválido | 400 |

---

## 9.7 La misma demostración desde la terminal

Si el dashboard no está disponible, todo se puede mostrar con comandos (con
`.env.generated` cargado, sección 9.3).

**Un pago con `curl`:**

```bash
KEY=$(uuidgen)
curl -s -X POST "$API_BASE_URL/v1/payments" \
  -H 'Content-Type: application/json' -H "Idempotency-Key: $KEY" \
  -d '{"seller_id":"sel_123","amount_minor":2500,"currency":"USD","payment_method":{"token":"tok_visa_approved"}}'
```

**El mismo pago otra vez** (mismo `KEY`): misma respuesta y el encabezado de replay:

```bash
curl -s -i -X POST "$API_BASE_URL/v1/payments" \
  -H 'Content-Type: application/json' -H "Idempotency-Key: $KEY" \
  -d '{"seller_id":"sel_123","amount_minor":2500,"currency":"USD","payment_method":{"token":"tok_visa_approved"}}' \
  | grep -i -E 'HTTP/|idempotent-replayed'
```

**Consultar el pago** (reemplazar `pay_…` por el `id` de la respuesta):

```bash
curl -s "$API_BASE_URL/v1/payments/pay_..."
```

**Seguirlo de punta a punta con el cliente:**

```bash
make demo
```

`client/demo.py` crea un pago aprobado y muestra, con el mismo `payment_id` y `event_id`: la
respuesta de la API, la fila de outbox con `sent_at`, el journal con sus dos líneas balanceadas, la
entrega en DynamoDB con estado `delivered` y la línea en el log del receptor.

**Ver los datos directamente:**

```bash
# PostgreSQL (sin instalar psql en el host)
docker exec -it t5-postgres psql -U t5app -d payments \
  -c "select id, status, amount_minor from payments order by created_at desc limit 5;"
docker exec -it t5-postgres psql -U t5app -d payments \
  -c "select account, sum(amount_minor) filter (where direction='D') debitos,
             sum(amount_minor) filter (where direction='C') creditos
      from ledger_entries group by account;"

# Webhooks recibidos por el vendedor
docker logs --tail 5 t5-webhook-receiver

# Colas y DLQ
make status

# Logs de una Lambda
make logs FN=ledger_worker
```

---

## 9.8 Correr las pruebas

Todas desde `prototype/`:

| Prueba | Comando | Resultado esperado |
|---|---|---|
| Infraestructura | `make test-infra` | 26 ✓ |
| Camino síncrono (P2) | `python3 -m unittest discover -s tests/p2_sync -v` | 18 pruebas OK (6 se saltan sin integración) |
| P2 contra la API real | `P2_INTEGRATION=1 python3 -m unittest discover -s tests/p2_sync -v` | 18 OK |
| Camino asíncrono (P3) | `python3 -m unittest discover -s tests/p3_async -v` | 15 OK |
| Cliente (P4) | `client/.venv/bin/python -m unittest discover -s tests/p4_client -t . -v` | 7 OK |
| Casos del contrato | `python3 client/scenarios.py` | 8 `PASS` |
| Casos desde el navegador | Dashboard → **Cases** → *Run all* | 14 de 14 |

Las pruebas de P2 y P3 imprimen líneas JSON de log mientras corren (incluidas advertencias
simuladas como `queue unavailable`); lo que cuenta es el `OK` final.

El cliente de carga y las pruebas de P4 necesitan `httpx`, en un entorno virtual propio (una sola
vez):

```bash
python3 -m venv client/.venv
client/.venv/bin/pip install -r client/requirements.txt
```

Todas las pruebas también se pueden lanzar desde el dashboard, en **Run** (*Check
infrastructure*, *P2 unit tests*, *P3 unit tests*, *P4 client tests*); la salida aparece en la
consola de esa pestaña.

---

## 9.9 Prueba de carga

```bash
client/.venv/bin/python client/loadtest.py --rps 5 --duration 30 --concurrency 16 --retry \
    --output /tmp/loadtest-5rps.csv
```

Imprime peticiones completadas, tasa de error, throughput y p50/p95/p99. Con las Lambdas calientes
y hasta 10 req/s todas las respuestas son 201 y el p95 queda por debajo de ~400 ms. Por encima de
20 req/s la máquina se satura (cada Lambda es un contenedor): **no** subir de 10 req/s durante una
presentación.

Desde el dashboard: **Run** → *Load test* (elige req/s y duración; la gráfica aparece al final).

---

## 9.10 Escenarios de falla

| Escenario | Comando | Duración | Qué hace | Qué se debe ver |
|---|---|---|---|---|
| A · instancia | `make chaos-a` | ~45 s | Carga a 4 req/s y mata el contenedor caliente de `payment-api` a los 10 s. | Todas las respuestas 201, 0 keys duplicadas. |
| B · zona (simulada) | `make chaos-b` | ~1,5 min | Mata las Lambdas calientes y detiene PostgreSQL ~30 s mientras una sonda consulta la API. | 503 o timeouts durante la falla; respuestas válidas otra vez ~35 s después. |
| C · base de datos | `make chaos-c` | ~5-6 min | Detiene PostgreSQL 180 s con carga de 3 req/s. | 503 con `Retry-After` durante la caída; la cola sube y se vacía al volver; tantos journals como pagos autorizados, DLQ en 0. |

Cada corrida deja su evidencia en `delivery_4/evidence/chaos-a|b|c/<fecha>/` (`summary.txt`,
CSV y `events.log`). Los parámetros se pueden cambiar con variables, por ejemplo
`DOWN_S=60 make chaos-c` para una caída más corta.

Recomendaciones para la presentación:

- El **escenario A** es corto y seguro: se puede correr en vivo.
- Los escenarios **B** y **C** detienen la base de datos y tardan más: mostrarlos desde la
  evidencia ya grabada (**Evidence** en el dashboard), o lanzar C al principio y volver a él al
  final.
- Después de B o C, esperar a que `make status` muestre las colas en 0 antes de seguir.

Si quedara algo en una DLQ, se puede reinyectar:

```bash
python3 chaos/redrive_dlq.py payment_events     # o notifications
# en el dashboard: Queues & webhooks → Redrive DLQ payment-events / notifications
```

---

## 9.11 Apagar el entorno

```bash
# detener el dashboard: Ctrl+C en su terminal
./teardown.sh       # destruye los recursos, detiene los contenedores y borra el estado local
```

Para volver a empezar desde cero: `./teardown.sh && ./setup.sh`.

---

## 9.12 Problemas frecuentes

| Síntoma | Causa y solución |
|---|---|
| `permission denied` en `/var/run/docker.sock` | El usuario no está en el grupo `docker`: `sudo usermod -aG docker $USER` y volver a iniciar sesión. |
| `port is already allocated` (4566, 5432 u 8080) | Otro proceso o contenedor usa el puerto (`ss -ltnp`). Detenerlo, o cambiar el puerto en `docker-compose.yml` (para 5432, también `DB_PORT` en `.env.generated`). |
| La primera petición tarda ~20 s o da timeout | Arranque en frío de la Lambda. Repetir; para la demo, calentar antes (sección 9.4). |
| `make demo` dice que `API_BASE_URL` no existe | Falta `.env.generated`: correr `./setup.sh`. |
| `terraform apply` falla después de reiniciar Docker | Floci guarda todo en memoria y el estado quedó viejo: `./teardown.sh && ./setup.sh`. |
| Un indicador del dashboard está en rojo | Ver `docker ps`; si falta un contenedor, `docker compose up -d` y luego `make deploy`. |
| Una cola no baja o hay mensajes en la DLQ | `make status`; esperar al relay (cada 1 min) o `make relay`; si siguen en la DLQ, `python3 chaos/redrive_dlq.py payment_events` (o `notifications`). |
| `ModuleNotFoundError: httpx` | Usar `client/.venv/bin/python` (sección 9.8). |
| El dashboard no abre en 8090 | Otro proceso usa el puerto: `DASHBOARD_PORT=8091 make dashboard`. |

---

## 9.13 Lista de comprobación antes de presentar

- [ ] `./teardown.sh && ./setup.sh` terminó con la prueba de humo en 404.
- [ ] `make test-infra` en verde.
- [ ] `make demo` y `python3 client/scenarios.py` ya corrieron (Lambdas calientes).
- [ ] `make dashboard` abierto, los cuatro indicadores en verde, una pestaña en **Overview**.
- [ ] Consola de Floci abierta en <http://localhost:4566/_floci/ui>.
- [ ] Una terminal en `prototype/` con `.env.generated` cargado.
- [ ] La presentación (`presentation/index.html`) abierta; la diapositiva 8 es la de la demo.
- [ ] Nada de credenciales ni datos personales en pantalla.
