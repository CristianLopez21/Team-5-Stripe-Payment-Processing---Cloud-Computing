# 3. Instalación y ejecución

## 3.1 Requisitos

| Herramienta | Versión | Notas |
|---|---|---|
| Docker Engine + plugin Compose | Docker ≥ 24, Compose v2 | Tu usuario debe poder ejecutar `docker` sin `sudo`. |
| Python | 3.10 o superior | Scripts, cliente y dashboard usan solo la biblioteca estándar. |
| `curl`, `zip`, `bash`, `make` | cualquiera | |
| Terraform | ≥ 1.6 (**opcional**) | Si no está, `scripts/tf.sh` usa la imagen `hashicorp/terraform:1.9.8`. |
| AWS CLI | v2 (**opcional**) | No hace falta: `scripts/floci.py` cubre estado, logs e invocaciones. |
| Navegador | cualquiera moderno | Para el dashboard. |

Puertos libres: **4566** (Floci), **5432** (PostgreSQL), **8080** (receptor de webhooks) y
**8090** (dashboard).

## 3.2 Levantar el entorno

```bash
cd prototype
./setup.sh
```

Tarda unos 2-3 minutos la primera vez (descarga imágenes) y ~1 minuto después. Hace, en orden:

```mermaid
flowchart LR
    s1["1 · revisa<br/>dependencias"] --> s2["2 · docker compose up<br/>Floci · PostgreSQL · receptor"]
    s2 --> s3["3 · aplica<br/>schema.sql"]
    s3 --> s4["4 · empaqueta<br/>src/* → build/*.zip"]
    s4 --> s5["5 · terraform apply<br/>42 recursos"]
    s5 --> s6["6 · escribe<br/>.env.generated"]
    s6 --> s7["7 · smoke test<br/>GET → 404"]
```

Al final verás:

```
✓ API responded HTTP 404: {"error":{"code":"not_found",...}}
Done. API: http://localhost:4566/restapis/t5api/dev/_user_request_
```

El 404 es correcto: el smoke test consulta un pago que no existe.

## 3.3 Verificar que todo está bien

```bash
make test-infra     # comprueba los 42 recursos del contrato
make status         # profundidad de colas y DLQ, funciones desplegadas
make demo           # un pago seguido por outbox, ledger y webhook
```

O con el dashboard:

```bash
make dashboard      # http://127.0.0.1:8090
```

Las cuatro píldoras de la barra superior (Floci, PostgreSQL, API Gateway, Webhook) deben estar en
verde. Ver [Dashboard](06-dashboard.md).

## 3.4 Cliente de prueba y pruebas unitarias

`demo.py`, `scenarios.py` y `mock_server.py` usan solo la biblioteca estándar. La prueba de carga
necesita `httpx`, así que el cliente tiene su propio entorno virtual:

```bash
cd prototype
python3 -m venv client/.venv
client/.venv/bin/pip install -r client/requirements.txt

set -a; source .env.generated; set +a       # exporta API_BASE_URL y la conexión a la BD
python3 client/demo.py
python3 client/scenarios.py
client/.venv/bin/python client/loadtest.py --rps 5 --duration 60 --concurrency 16 --retry \
    --output /tmp/carga.csv

# pruebas unitarias
python3 -m unittest discover -s tests/p2_sync -v           # camino síncrono
python3 -m unittest discover -s tests/p3_async -v          # camino asíncrono
client/.venv/bin/python -m unittest discover -s tests/p4_client -t . -v
P2_INTEGRATION=1 python3 -m unittest discover -s tests/p2_sync -v   # integración contra Floci
```

## 3.5 Comandos del día a día

| Comando | Qué hace |
|---|---|
| `make help` | Lista todos los objetivos. |
| `make dashboard` | Interfaz web en `http://127.0.0.1:8090`. |
| `make demo` | Flujo de punta a punta con `client/demo.py`. |
| `make status` | Mensajes visibles, en vuelo y en DLQ; funciones desplegadas. |
| `make logs FN=ledger_worker` | Sigue los logs de una función. |
| `make invoke FN=bank_sim PAYLOAD='{"token":"tok_card_declined"}'` | Invoca una función directamente. |
| `make relay` | Invoca el outbox relay cada 60 s a mano. |
| `make redeploy-fn FN=payment_api` | Reempaqueta y redespliega una sola función (~15 s). |
| `make deploy` | Reempaqueta todo y aplica Terraform sin reiniciar contenedores. |
| `make schema` | Reaplica `contracts/schema.sql` (idempotente). |
| `make chaos-a` / `chaos-b` / `chaos-c` / `chaos` | Escenarios de falla (ver [Resiliencia](05-resiliencia-y-resultados.md)). |
| `docker logs -f t5-webhook-receiver` | Webhooks que recibió el "vendedor". |
| `psql postgresql://t5app:t5localpass@localhost:5432/payments` | Base de datos desde el host. |
| `http://localhost:4566/_floci/ui` | Consola web de Floci (colas, tablas, funciones). |

## 3.6 Apagar

```bash
./teardown.sh       # detiene los contenedores y borra el estado local (Floci guarda todo en memoria)
```

## 3.7 Problemas frecuentes

| Síntoma | Solución |
|---|---|
| `permission denied` en `/var/run/docker.sock` | `sudo usermod -aG docker $USER` y vuelve a iniciar sesión. |
| Puerto 4566, 5432, 8080 u 8090 ocupado | Libera el puerto. Para el dashboard: `DASHBOARD_PORT=9000 make dashboard`. |
| La primera petición tarda ~20 s | Es el arranque en frío: Floci descarga la imagen de Lambda la primera vez. |
| La primera petición aprobada sale con `fallback_used: true` | El arranque en frío de `fraud-scoring` supera su timeout de 0.3 s y se aplica la política de respaldo. Las siguientes salen normales. |
| `terraform apply` falla tras reiniciar Docker | Floci guarda todo en memoria: `./teardown.sh && ./setup.sh`. |
| Una Lambda no llega a `postgres` | `docker inspect <contenedor> --format '{{json .NetworkSettings.Networks}}'` debe mostrar `t5-net`. |
| `Runtime.ImportModuleError` | Falta el módulo en `src/<fn>/requirements.txt` o el archivo no es `src/<fn>/handler.py`. |
| La prueba de carga del dashboard falla con `No module named httpx` | Crea `client/.venv` (sección 3.4). |
| El dashboard muestra "dashboard sin conexión" | El servidor (`make dashboard`) no está corriendo. |
| Píldoras en rojo en el dashboard | El entorno está abajo: `./setup.sh`. |

## 3.8 Modo AWS (no probado)

AWS Academy no se habilitó, así que este modo **no se ejecutó**. Está escrito para las
restricciones del Learner Lab:

```bash
export USE_EMULATOR=false
export TF_VAR_lab_role_arn=arn:aws:iam::<cuenta>:role/LabRole
export TF_VAR_db_password='<contraseña fuerte>'
./setup.sh                      # crea RDS (~10 min), aplica el esquema y escribe .env.generated
USE_EMULATOR=false ./teardown.sh
```

Siguiente: [Casos y demostraciones](04-casos-y-demostraciones.md).
